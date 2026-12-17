"""Fixture-scoped, complete CTC sequence scores on the inference device."""
from __future__ import annotations

from functools import lru_cache

import torch

from .ocr_gpu import ALPHABET, scores, tokenize


# One warp evaluates a whole image/name pair. Each lane stores the state
# ending in its glyph and the blank immediately before it. Repeated letters
# may only arrive via the blank. All lanes participate in the shuffle.
_SOURCE = r"""
__device__ __forceinline__ float addlog(float x, float y) {
    if (isinf(x) && x < 0.f) return y;
    if (isinf(y) && y < 0.f) return x;
    return fmaxf(x, y) + log1pf(expf(-fabsf(x - y)));
}
extern "C" __global__ void score_roster(
    const float* __restrict__ lp, const int* __restrict__ words,
    float* __restrict__ output, int pairs, int steps, int names) {
    int pair = (blockIdx.x * blockDim.x + threadIdx.x) >> 5;
    if (pair >= pairs) return;
    int lane = threadIdx.x & 31;
    const int* name = words + (pair % names) * 17;
    int length = name[16];
    int glyph = lane < 16 ? name[lane] : 0;
    int last = __shfl_up_sync(0xffffffff, glyph, 1);
    float empty = -__int_as_float(0x7f800000);
    float a = lane == 0 ? 0.f : empty;
    float b = empty;
    const float* input = lp + (pair / names) * steps * 38;
    for (int t = 0; t < steps; ++t) {
        float prev = __shfl_up_sync(0xffffffff, b, 1);
        if (!lane) prev = empty;
        float next = addlog(a, b);
        if (glyph != last && lane) next = addlog(next, prev);
        a = addlog(a, prev) + input[t * 38];
        b = glyph ? next + input[t * 38 + glyph] : empty;
    }
    float prev = __shfl_up_sync(0xffffffff, b, 1);
    if (lane == length) output[pair] = addlog(a, prev);
}
"""


def _encode(labels, device):
    rows = [tokenize(k) for k in labels]
    if not rows or any(not 1 <= len(row) <= 16 for row in rows):
        raise ValueError("Expected complete names of 1–16 characters")
    return torch.tensor([row + [0] * (16 - len(row)) + [len(row)] for row in rows],
                        dtype=torch.int32, device=device)


def _run(kernel, logits, tokens):
    n, steps, classes = logits.shape
    if classes != 38 or tokens.shape[1] != 17 or tokens.dtype != torch.int32:
        raise ValueError("Incompatible CTC tensor")
    output = torch.empty((n, len(tokens)), dtype=torch.float32, device=logits.device)
    if n:
        lp = logits.float().log_softmax(-1).contiguous()
        pairs = output.numel()
        kernel(grid=((pairs + 3) // 4, 1, 1), block=(128, 1, 1),
               args=[lp, tokens, output, pairs, steps, len(tokens)])
    return output


@lru_cache(maxsize=2)
def _verified(device):
    from .kernels import compile_kernel
    kernel = compile_kernel(device, _SOURCE, "score_roster")
    names = ("XX", "A", "A_0", "AAABBB", "SUPER_PLAYER", "0Z" * 8, "Q" * 16)
    encoded = _encode(names, device)
    seed = torch.Generator(device=device).manual_seed(566)
    for count, width in ((3, 5), (1, 32), (64, 48)):
        logits = torch.randn((count, width, 38), generator=seed, device=device) * 3.
        expected = scores(logits, names)
        actual = _run(kernel, logits, encoded)
        torch.testing.assert_close(actual, expected, rtol=2e-6, atol=1e-4)
        if not torch.equal(actual.argmax(1), expected.argmax(1)):
            raise ValueError("Roster rank parity failed")
    return kernel


class RosterScores:
    """Precompute the fixture vocabulary. Rank accounts, never duplicate aliases."""

    def __init__(self, table, device, *, fused=True):
        self.table = dict(table)
        self.labels = tuple(sorted(table))
        if not self.labels or any(set(k) - set(ALPHABET) for k in self.labels):
            raise ValueError("Expected an unambiguous ASCII roster")
        accounts = sorted(set(table.values()))
        if any(int(u) <= 0 for u in accounts):
            raise ValueError("Unbound roster account")
        self.tokens = _encode(self.labels, device)
        self.accounts = torch.tensor(accounts, device=device, dtype=torch.int64)
        self.uids = tuple(accounts)
        self.index = torch.tensor([accounts.index(table[t]) for t in self.labels],
                                  device=device, dtype=torch.int64)
        self.kernel = (_verified(self.tokens.device) if self.tokens.is_cuda and fused else None)

    def __call__(self, logits):
        if logits.device != self.tokens.device or logits.ndim != 3 or logits.shape[-1] != 38:
            raise ValueError("Incompatible model and roster")
        if self.kernel is None:
            return scores(logits, self.labels)
        return _run(self.kernel, logits, self.tokens)

    def _rank(self, logits, k):
        values = self(logits)
        by_user = values.new_full((len(values), len(self.accounts)), -torch.inf)
        by_user.scatter_reduce_(1, self.index.expand(len(values), -1), values, "amax", include_self=True)
        return by_user.topk(min(k, len(self.accounts)), dim=1)

    def top(self, logits, k=3):
        likelihood, selected = self._rank(logits, k)
        return self.accounts[selected], likelihood

    def recognize(self, logits, *, min_confidence=.90, min_margin=3.0):
        """One compact transfer for the transcript, top three and safe proposal.

        Send small roster indices to the host. User IDs must never pass through
        a lower precision representation. Greedy confidence, account margin and
        full-name score use the same criteria as the rollback model.
        """
        likelihood, selected = self._rank(logits, 3)
        width = logits.shape[1]
        k = selected.shape[1]
        prob, code = logits.float().softmax(-1).max(dim=-1)
        accepted = code > 0
        accepted[:, 1:] &= code[:, 1:] != code[:, :-1]
        packed = torch.cat((selected.float(), likelihood, code.float() * accepted,
                            prob * accepted), 1).cpu().tolist()
        words, proposals, ranked, scores = [], [], [], []
        for row in packed:
            ids = [self.uids[int(i)] for i in row[:k]]
            values = row[k:2*k]
            i = 2*k
            tag = "".join(ALPHABET[int(c)-1] for c in row[i:i+width] if c > 0)
            confidence = sum(row[i+width:]) / max(1, len(tag))
            choice = None
            if (tag and self.table.get(tag) == ids[0] and confidence >= min_confidence
                    and (k == 1 or values[0] - values[1] >= min_margin)
                    and values[0] / len(tag) > -.6):
                choice = (ids[0], round(confidence, 4))
            words.append((tag, confidence))
            proposals.append(choice)
            ranked.append(ids)
            scores.append(values)
        return words, proposals, ranked, scores
