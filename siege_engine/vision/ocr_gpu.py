"""Small 37-symbol name reader with one additional CTC blank.

The network is a proposal generator. The roster score belongs to the complete
sequence, including repeated characters. Never resolve a tie between accounts
by position, playing time or a coincidental substring.
"""
from __future__ import annotations

from collections import defaultdict
import re
import string
import torch
from torch import nn
from torch.nn import functional as F

ALPHABET = string.ascii_uppercase + string.digits + "_"
TOKENS = {c: i + 1 for i,c in enumerate(ALPHABET)}
BLANK = 0


def key(text):
    return re.sub("[^A-Z0-9_]", "", str(text).upper())


def tokenize(label):
    return [TOKENS[c] for c in key(label)]


class Reader(nn.Module):
    """Original single-channel checkpoint, kept readable for rollback."""
    def __init__(self):
        super().__init__()
        layers = []
        for cin, cout, stride in [(1,24,(2,2)), (24,48,(2,2)), (48,64,(2,1)), (64,96,(1,1))]:
            layers.extend((nn.Conv2d(cin, cout, 3, stride, 1, bias=False),
                           nn.BatchNorm2d(cout), nn.SiLU()))
        self.visual = nn.Sequential(*layers, nn.Conv2d(96,96,(3,1)), nn.SiLU())
        self.memory = nn.GRU(96, 64, batch_first=True, bidirectional=True)
        self.head = nn.Linear(128, len(ALPHABET)+1)

    def forward(self, image):
        columns = self.visual(image).squeeze(2).transpose(1,2)
        sequence, _ = self.memory(columns)
        return self.head(sequence)


class _Residual(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.branch = nn.Sequential(
            nn.Conv2d(channels, channels, 3, 1, 1, bias=False),
            nn.BatchNorm2d(channels), nn.SiLU(),
            nn.Conv2d(channels, channels, 3, 1, 1, bias=False),
            nn.BatchNorm2d(channels))

    def forward(self, image):
        return F.silu(image + self.branch(image))


class ResidualReader(nn.Module):
    """Six spatial convolutions, two residual blocks and a two-layer BiGRU.

    The 37 printable classes occupy indices 1–37. CTC requires a distinct
    blank at zero. Retain two vertical cells per time step for glyph detail.
    """
    shape = (3, 32, 192)
    steps = 48

    def __init__(self):
        super().__init__()
        self.visual = nn.Sequential(
            nn.Conv2d(3, 24, 3, 2, 1, bias=False), nn.BatchNorm2d(24), nn.SiLU(),
            _Residual(24), nn.MaxPool2d((2, 1)),
            nn.Conv2d(24, 48, 3, 2, 1, bias=False), nn.BatchNorm2d(48), nn.SiLU(),
            _Residual(48), nn.MaxPool2d((2, 1)))
        self.memory = nn.GRU(96, 56, num_layers=2, batch_first=True, bidirectional=True)
        self.head = nn.Linear(112, len(ALPHABET) + 1)

    def forward(self, image):
        columns = self.visual(image).flatten(1, 2).transpose(1, 2)
        sequence, _ = self.memory(columns)
        return self.head(sequence)


def read_model(path, device):
    obj = torch.load(path, weights_only=True, map_location="cpu")
    if obj["alphabet"] != ALPHABET or obj["version"] not in (1, 2):
        raise ValueError("Incompatible text alphabet")
    model = ResidualReader() if obj["version"] == 2 else Reader()
    model.load_state_dict(obj["state"])
    return model.eval().to(device)


def roster(aliases):
    by_key = defaultdict(set)
    merged = defaultdict(set)
    for uid, values in aliases.items():
        for label in values:
            name = key(label)
            # Even a spelling too long to decode can collide once the
            # shirt renderer drops its separators. It still vetoes a match.
            compact = name.replace("_","")
            merged[compact].add(int(uid))
            if 4 <= len(name) <= 16 and not name.isdigit():
                by_key[name].add(int(uid))
    # A tag shared by several players remains ambiguous. Also exclude strings
    # colliding after separators have been removed.
    return {name: next(iter(ids)) for name,ids in by_key.items()
            if len(ids) == len(merged[name.replace("_","")]) == 1}


def scores(logits, labels):
    """Vectorized forward algorithm over [image, roster, CTC state] in log space."""
    if not labels:
        return logits.new_empty((len(logits),0), dtype=torch.float32)
    tokens = [tokenize(k) for k in labels]
    if min(map(len, tokens)) < 1:
        raise ValueError("Empty name")
    length = max(map(len, tokens))
    sequence = [[0] + [item for token in row for item in (token,0)] +
                [0]*(2*(length-len(row))) for row in tokens]
    ix = torch.tensor(sequence, device=logits.device, dtype=torch.long)
    ends = torch.tensor([2*len(s) for s in tokens], device=logits.device)
    skip = torch.zeros_like(ix, dtype=torch.bool)
    skip[:,2:] = (ix[:,2:] != 0) & (ix[:,2:] != ix[:,:-2])
    lp = logits.float().log_softmax(-1)
    alpha = lp.new_full((logits.shape[0], len(labels), ix.size(1)), -torch.inf)
    alpha[:,:,0] = 0.
    for step in lp.unbind(1):
        advance = F.pad(alpha[:,:,:-1], (1,0), value=-torch.inf)
        jump = F.pad(alpha[:,:,:-2], (2,0), value=-torch.inf).masked_fill(~skip, -torch.inf)
        alpha = torch.logaddexp(torch.logaddexp(alpha, advance), jump) + step[:,ix]
    index = ends[None,:,None].expand(len(logits), -1, 1)
    return torch.logaddexp(alpha.gather(2,index), alpha.gather(2,index-1)).squeeze(-1)


def greedy(logits):
    prob, code = logits.float().softmax(-1).max(dim=-1)
    accepted = (code != F.pad(code[:,:-1], (1,0))) & (code > 0)
    # Transfer only the compact transcript and per-character confidence.
    rows = torch.stack((code.float() * accepted, prob * accepted), 2).cpu().tolist()
    result = []
    for row in rows:
        nonblank = [(ALPHABET[int(c)-1], q) for c,q in row if c > 0]
        result.append(("".join(c for c,_ in nonblank),
                       sum(q for _,q in nonblank) / max(1,len(nonblank))))
    return result


@torch.inference_mode()
def identify(logits, table, *, min_confidence=.90, min_margin=3.0):
    """The unconstrained transcription must itself match a unique verified alias."""
    result = [None] * len(logits)
    if not table or not len(result):
        return result
    tags = list(table)
    likely = greedy(logits)
    indices = [i for i,(tag,q) in enumerate(likely) if tag in table and q >= min_confidence]
    if not indices:
        return result
    values = scores(logits[indices], tags)
    accounts = sorted(set(table.values()))
    owners = torch.tensor([accounts.index(table[t]) for t in tags],
                          dtype=torch.long, device=logits.device)
    best = values.new_full((len(values), len(accounts)+1), -torch.inf)
    best.scatter_reduce_(1, owners.expand(len(values), -1), values, "amax", include_self=True)
    top, ids = best.topk(2)
    for i, uid, pair in zip(indices, ids[:,0].tolist(), top.tolist(), strict=True):
        tag, confidence = likely[i]
        if (accounts[uid] == table[tag] and pair[0] - pair[1] >= min_margin and
                pair[0] / len(tag) > -.6):
            result[i] = (accounts[uid], round(confidence,4))
    return result


@torch.inference_mode()
def scores_with_null(logits, table, *, min_mean_prob: float = 0.40):
    """Return full roster CTC log-likelihood ratios relative to unconstrained greedy null model.

    Unlike `identify()`, this NEVER discards frames with a single blurred character error.
    Instead it returns `(accounts, llr_matrix)` of shape `[B, len(accounts)]` where positive
    values favor a roster account over an arbitrary unknown/custom string, ready for
    tracklet-level clipped evidence accumulation.
    """
    accounts = sorted(set(table.values()))
    if not table or len(logits) == 0:
        return accounts, logits.new_zeros((len(logits), len(accounts)), dtype=torch.float32)
    tags = list(table)
    lp = logits.float().log_softmax(-1)
    # Unconstrained greedy path log-prob acts as the open-vocabulary null model L_null.
    max_lp, max_code = lp.max(dim=-1)
    null_score = max_lp.sum(dim=-1)  # [B]
    nonblank = max_code > 0
    mean_prob = torch.where(
        nonblank.any(dim=-1),
        (max_lp.exp() * nonblank).sum(dim=-1) / nonblank.sum(dim=-1).clamp(min=1),
        torch.zeros_like(null_score),
    )

    values = scores(logits, tags)  # [B, len(tags)]
    owners = torch.tensor([accounts.index(table[t]) for t in tags],
                          dtype=torch.long, device=logits.device)
    best = values.new_full((len(logits), len(accounts)), -torch.inf)
    best.scatter_reduce_(1, owners.expand(len(logits), -1), values, "amax", include_self=True)

    # Log-likelihood ratio vs unconstrained null path, clipped per frame to bound outliers.
    llr = (best - null_score[:, None]).clamp(min=-6.0, max=6.0)
    # Zero out completely illegible frames so they contribute neutral evidence.
    llr = torch.where(mean_prob[:, None] >= min_mean_prob, llr, torch.zeros_like(llr))
    return accounts, llr


def accumulate_tracklet_ctc(
    llr_matrix,
    accounts: list[int],
    *,
    min_frames: int = 2,
    min_total_llr: float = -3.0,
    min_margin: float = 3.5,
):
    """Sum clipped frame-level CTC log-likelihood ratios across an unbroken tracklet.

    Returns `(uid, posterior_conf)` or `None` when evidence is ambiguous or favors unknown text.
    """
    if len(accounts) == 0 or len(llr_matrix) < min_frames:
        return None
    arr = llr_matrix.detach().cpu().numpy() if hasattr(llr_matrix, "detach") else llr_matrix
    totals = arr.sum(axis=0)  # [num_accounts]
    if len(totals) == 1:
        best_idx = 0
        best_val = float(totals[0])
        margin = best_val - (-6.0 * len(arr))
    else:
        order = totals.argsort()[::-1]
        best_idx = int(order[0])
        best_val = float(totals[best_idx])
        margin = best_val - float(totals[int(order[1])])
    if best_val < min_total_llr or margin < min_margin:
        return None
    # Softmax posterior over roster + explicit null hypothesis (at 0.0)
    shifted = totals - max(best_val, 0.0)
    z = float(sum(float(torch.tensor(v).exp()) for v in shifted)) + float(torch.tensor(-max(best_val, 0.0)).exp())
    post = float(torch.tensor(best_val - max(best_val, 0.0)).exp()) / max(z, 1e-12)
    return int(accounts[best_idx]), round(min(0.9999, post), 4)
