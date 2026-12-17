"""Train an isolated six-layer ASCII-37 candidate without consulting test labels."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import time

import cv2
import numpy as np
import torch
from torch.nn import functional as F

from .ocr_corpus import HELD, sha
from .ocr_data import sources, audit, training
from .ocr_gpu import ALPHABET, ResidualReader, tokenize, greedy
from .ocr_train import distance


def _synthetic(path):
    with np.load(path, allow_pickle=False) as data:
        images, labels = data["images"], data["labels"].tolist()
    if (len(labels) != len(images) or not labels or images.dtype != np.uint8
            or images.shape[1:] not in ((24, 128), (32, 192))
            or any(not 1 <= len(s) <= 16 or set(s) - set(ALPHABET) for s in labels)):
        raise ValueError("Invalid synthetic OCR data")
    return torch.from_numpy(images), labels


def _resize(batch):
    if batch.shape[-2:] == (24, 128):
        batch = F.interpolate(batch, (32, 171), mode="bicubic", align_corners=False)
        batch = F.pad(batch.clamp_(0, 255), (0, 21), value=255)
    return batch.expand(-1, 3, -1, -1)


def _encode(labels, device):
    rows = [tokenize(k) for k in labels]
    lengths = torch.tensor([len(row) for row in rows], dtype=torch.long)
    encoded = torch.tensor([row + [0] * (16 - len(row)) for row in rows],
                           dtype=torch.long, device=device)
    return lengths, encoded


def _normalize(images, augment):
    images = (235. - images) / 120.
    if augment:
        n = len(images)
        gain = torch.rand(n, 1, 1, 1, device=images.device) * .44 + .78
        noise = torch.randn(n, 1, 32, 192, device=images.device) * .035
        images = images * gain + noise
    return images.contiguous(memory_format=torch.channels_last)


@torch.inference_mode()
def _diagnostic(net, images, labels):
    net.eval()
    words = []
    for group in images.split(128):
        x = _normalize(_resize(group[:, None].float()), False)
        words.extend(s for s, _ in greedy(net(x)))
    return dict(n=len(words), correct=sum(x == y for x, y in zip(words, labels, strict=True)),
                cer=sum(distance(x, y) for x, y in zip(words, labels, strict=True)) /
                sum(map(len, labels)))


def train(synthetic, public, out, *, captures=(), steps=5000, batch=128, seed=4709,
          device="cuda", real_fraction=.18, style=None, style_fraction=.25, captions=None,
          caption_share=None, teacher_database=None):
    """Use only the training partition for weak labels and augmentation.

    The synthetic holdout is a convergence check, separate from the frozen
    fixture evaluation. No evaluation image is sampled or scored in training.
    """
    if out.exists() or out.with_suffix(".json").exists():
        raise FileExistsError(out)
    if not (0 <= real_fraction <= .5 and 0 <= style_fraction <= .5) or batch < 4 or steps < 1:
        raise ValueError("Invalid OCR training settings")
    if caption_share is not None and (not 0 <= caption_share <= 1 or style is None or captions is None):
        raise ValueError("Caption mix requires both synthetic banks and a fraction in [0,1]")
    scripts = {name:sha(Path(__file__).with_name(name)) for name in
               ("ocr_corpus.py", "ocr_data.py", "ocr_gpu.py", "ocr_distill.py")}
    if device == "cuda":
        from siege_ai_v2.gpu_bench import guard
        guard()
    else:
        def guard():
            return None
    torch.set_num_threads(1)
    cv2.setNumThreads(1)
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    shards = sources(public, captures)
    inventory = audit(shards)
    teacher_proof = None
    if teacher_database is None:
        real = list(training(shards))
    else:
        from .ocr_teacher import confirmed_training
        real, teacher_proof = confirmed_training(shards,teacher_database)
    if not real:
        raise ValueError("No compatible, repeated, fixture-bound teacher labels")
    base, labels = _synthetic(synthetic)
    test = min(768, len(base) // 10)
    if not test:
        raise ValueError("Too few independent synthetic samples")
    valid_x = base[-test:].to(device)
    valid_y = labels[-test:]
    raw = base[:-test].to(device)
    targets = labels[:-test]
    actual = torch.from_numpy(np.stack([im for im, _ in real])).to(device).permute(0, 3, 1, 2)
    extra = None
    style_labels = []
    if style is not None:
        recipe = json.loads(style.with_suffix(".json").read_bytes())
        if (recipe["sha"] != sha(style) or recipe["sources"]["held"] != inventory["held"]
                or not all(row in inventory["files"] for row in recipe["sources"]["files"])):
            raise ValueError("Style corpus was not derived from this training partition")
        extra, style_labels = _synthetic(style)
    if captions is not None:
        caption_receipt = json.loads(captions.with_suffix(".json").read_bytes())
        if (caption_receipt["sha"] != sha(captions) or caption_receipt["source"] != "synthetic_uppercase"
                or caption_receipt["generator"] != sha(Path(__file__).with_name("ocr_caption.py"))):
            raise ValueError("Invalid synthetic caption receipt")
        generated, new_labels = _synthetic(captions)
        if len(generated) != caption_receipt["count"] or generated.shape[1:] != (32,192):
            raise ValueError("Incompatible caption bank")
        extra = generated if extra is None else torch.cat((extra, generated))
        style_labels.extend(new_labels)
        del generated
    if extra is not None:
        extra = extra.to(device)
    text = targets + style_labels + [s for _, s in real]
    lengths, enc = _encode(text, device)
    n = len(targets)
    m = n + len(style_labels)
    print("synthetic", n, "style", m-n, "teacher", len(real), "held", HELD, flush=True)
    net = ResidualReader().to(device=device, memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=.0025, weight_decay=.003, fused=device == "cuda")
    schedule = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=.0025, total_steps=steps,
                                                    pct_start=.09) if steps >= 15 else None
    size = torch.full((batch,), net.steps, dtype=torch.long)
    log = []
    start = check = time.monotonic()
    for step in range(1, steps + 1):
        if time.monotonic() >= check:
            guard()
            check = time.monotonic() + 1
        net.train()
        real_count = int(batch * real_fraction) if step > steps * .32 else 0
        styled = int((batch - real_count) * style_fraction) if extra is not None else 0
        examples = batch - real_count - styled
        regular_ix = rng.integers(0,n,examples)
        if caption_share is None:
            styled_ix = rng.integers(n,m,styled) if styled else []
        else:
            cut = m - caption_receipt["count"]
            upper = round(styled * caption_share)
            styled_ix = np.concatenate((rng.integers(n,cut,styled-upper),rng.integers(cut,m,upper)))
        indices = np.concatenate((regular_ix,styled_ix,rng.integers(m,len(text),real_count))).astype(np.int64)
        ids = torch.from_numpy(indices)
        ix = ids.to(device)
        parts = [_resize(raw[ix[:examples], None].float())]
        if styled:
            parts.append(_resize(extra[ix[examples:examples+styled] - n, None].float()))
        if real_count:
            parts.append(actual[ix[-real_count:] - m].float())
        images = _normalize(torch.cat(parts), True)
        opt.zero_grad(set_to_none=True)
        with torch.autocast(device_type=device, dtype=torch.bfloat16, enabled=device == "cuda"):
            logits = net(images)
        logp = logits.float().log_softmax(2).transpose(0, 1)
        loss = F.ctc_loss(logp, enc[ix], size, lengths[ids], blank=0, zero_infinity=False)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 3.)
        opt.step()
        if schedule is not None:
            schedule.step()
        if step == 1 or step % 600 == 0 or step == steps:
            guard()
            value = float(loss.detach())
            if not np.isfinite(value):
                raise ValueError("Nonfinite CTC loss")
            info = dict(step=step, loss=round(value, 5),
                        synthetic=_diagnostic(net, valid_x, valid_y),
                        seconds=round(time.monotonic() - start, 3))
            log.append(info)
            print(json.dumps(info), flush=True)
    guard()
    blob = io.BytesIO()
    torch.save(dict(version=2, alphabet=ALPHABET, state=net.cpu().state_dict(),
                    seed=seed, step=steps, released=False), blob)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as file:
        file.write(blob.getvalue())
    receipt = dict(version=2, model_sha=sha(out), training=inventory,
                   synthetic_sha=sha(synthetic), style_sha=sha(style) if style else None,
                   scripts=scripts, style_fraction=style_fraction if extra is not None else 0.,
                   captions_sha=sha(captions) if captions is not None else None,
                   captions_count=caption_receipt["count"] if captions is not None else 0,
                   style_review_sha=recipe.get("review_sha") if style is not None else None,
                   teacher_count=len(real), teacher_proof=teacher_proof, style_count=m-n, synthetic_count=n,
                   architecture="6-conv residual / 2-layer BiGRU / 37 symbols + blank",
                   parameters=sum(p.numel() for p in net.parameters()), seed=seed,
                   steps=steps, batch=batch, real_fraction=real_fraction, caption_share=caption_share, log=log,
                   release=False)
    with out.with_suffix(".json").open("x", encoding="utf-8") as file:
        json.dump(receipt, file, indent=2, allow_nan=False)
    return receipt


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("synthetic", "public", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--style", type=Path)
    cli.add_argument("--captions", type=Path)
    cli.add_argument("--teacher-database", type=Path,
                     help="Restrict real samples to repeated exact teacher words on a frozen fixture roster")
    cli.add_argument("--capture", dest="captures", action="append", type=Path, default=[])
    cli.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    cli.add_argument("--steps", type=int, default=5000)
    cli.add_argument("--batch", type=int, default=128)
    cli.add_argument("--seed", type=int, default=4709)
    cli.add_argument("--real-fraction", type=float, default=.18)
    cli.add_argument("--style-fraction", type=float, default=.25)
    cli.add_argument("--caption-share", type=float)
    train(**vars(cli.parse_args()))
