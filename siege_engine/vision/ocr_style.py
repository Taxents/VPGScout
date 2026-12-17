"""Generate new, meaningless strings from segmented, training-only FC nameplates.

This augments the installed font renders with real HUD typography and blur.
Sprites are transient. Each synthetic string must differ from the source
teacher texts, and no held-out fixture is used to construct the glyph bank.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random

import cv2
import numpy as np

from .ocr_corpus import sha
from .ocr_data import sources, audit, training
from .ocr_gpu import ALPHABET


def segment(image, text):
    """Use only full strings separated at every glyph at stable contrast."""
    plane = image[:, :, 0]
    options = []
    for threshold in range(75, 220, 12):
        cols = (plane < threshold).any(0)
        starts = np.flatnonzero(cols & ~np.r_[False, cols[:-1]])
        stops = np.flatnonzero(cols & ~np.r_[cols[1:], False]) + 1
        if len(starts) != len(text):
            continue
        widths = stops - starts
        if widths.min() < 2 or widths.max() > 18:
            continue
        heights = np.array([np.sum((plane[:, x:y] < threshold).any(1))
                            for x, y in zip(starts, stops, strict=True)])
        if heights.min() < 4 or heights.max() > 22:
            continue
        options.append((starts, stops))
    if len(options) < 2:
        return []
    starts, stops = options[len(options) // 2]
    return [(c, plane[:, max(0, x-1):y+1].copy())
            for c, x, y in zip(text, starts, stops, strict=True)]


def render(bank, forbidden, count, seed):
    rng = random.Random(seed)
    gen = np.random.default_rng(seed)
    letters = sorted(k for k in ALPHABET if len(bank.get(k, [])) >= 3)
    if len(letters) < 20:
        raise ValueError("Insufficient independent glyph variety for augmentation")
    output = np.full((count, 32, 192), 255, np.uint8)
    labels = []
    for i in range(count):
        for _ in range(200):
            word = "".join(rng.choices(letters, k=rng.randint(4, 14)))
            if word.isdigit() or word in forbidden:
                continue
            parts = [rng.choice(bank[c]) for c in word]
            if rng.random() < .6:
                parts = [im[:, 1:] for im in parts]
            image = np.concatenate(parts, axis=1)
            width = round(image.shape[1] * rng.uniform(.85, 1.65))
            if 12 <= width <= 183:
                break
        else:
            raise ValueError("Could not assemble a complete strip")
        height = rng.randint(27, 34)
        image = cv2.resize(image, (width, height), interpolation=cv2.INTER_CUBIC)
        if rng.random() < .32:
            image = cv2.GaussianBlur(image, (3, 3), rng.uniform(.22, .72))
        alpha = rng.uniform(.72, 1.23)
        left = rng.randint(1, 6)
        top = rng.randint(0, max(0, 32 - height))
        plane = 255. - (255. - image[:32].astype(np.float32)) * alpha
        plane += gen.normal(0., rng.uniform(0., 4.), plane.shape)
        output[i, top:top+len(plane), left:left+width] = np.clip(plane, 0, 255).astype(np.uint8)
        labels.append(word)
    return output, np.asarray(labels, dtype="U16")


def glyph_bank(shards, review=None):
    """Keep the original teacher's symbols only at explicitly reviewed positions.

    The review can reject mis-segmented glyphs but cannot supply new labels.
    Every accepted glyph must match a crop in the training partition.
    """
    allowed = None
    if review is not None:
        rows = json.loads(Path(review).read_bytes())
        if rows.get("schema") != 1 or rows.get("review") not in ("assistant_visual","human_review"):
            raise ValueError("Invalid training glyph review")
        allowed = {(v["image"], v["position"], v["digest"], v["symbol"])
                   for v in rows["accept"]}
        if not allowed or len(allowed) != len(rows["accept"]):
            raise ValueError("Missing or repeated glyph review")
    bank = defaultdict(list)
    forbidden = set()
    accepted = 0
    for image, text in training(shards):
        forbidden.add(text)
        parts = segment(image, text)
        selected = 0
        if parts and allowed is not None:
            source = hashlib.sha256(image.tobytes()).hexdigest()
        for i, (c, glyph) in enumerate(parts):
            if allowed is not None:
                token = source, i, hashlib.sha256(glyph.tobytes()).hexdigest(), c
                if token not in allowed:
                    continue
                allowed.remove(token)
            bank[c].append(glyph)
            selected += 1
        accepted += int(selected > 0)
    if allowed:
        raise ValueError("A selected training glyph is missing or has changed")
    return bank, forbidden, accepted


def create(public, out, *, captures=(), count=32768, seed=46193, review=None):
    if out.exists() or out.with_suffix(".json").exists():
        raise FileExistsError(out)
    if not 1 <= count <= 100_000:
        raise ValueError("Invalid training strip count")
    cv2.setNumThreads(1)
    shards = sources(public, captures)
    inventory = audit(shards)
    bank, forbidden, accepted = glyph_bank(shards, review)
    images, labels = render(bank, forbidden, count, seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as file:
        np.savez(file, images=images, labels=labels)
    report = dict(sha=sha(out), seed=seed, count=count, sources=inventory,
                  review_sha=sha(review) if review else None,
                  accepted=accepted, glyphs={k:len(v) for k,v in sorted(bank.items())},
                  stretch=[.85, 1.65], alpha=[.72, 1.23])
    with out.with_suffix(".json").open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
    print("training-only strips", accepted, "classes", len(bank), "renders", count, flush=True)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--public", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--review", type=Path)
    cli.add_argument("--capture", dest="captures", action="append", type=Path, default=[])
    cli.add_argument("--count", type=int, default=32768)
    cli.add_argument("--seed", type=int, default=46193)
    create(**vars(cli.parse_args()))
