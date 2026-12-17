"""Rebuild training pairs from available original recordings. No player joins.

The prior scan only retained position, account and confidence. It deliberately
discarded text and images. A teacher vote is a weak training label. It cannot
certify a player identity or act as independent ground truth.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import re
import time
import cv2
import numpy as np

from .decoder import inspect, frames
from .trt_runtime import ROOT
from siege_ai_v2.gpu_bench import guard
from siege_ai_v2.scouting_nameplates import plates


def text(s):
    return re.sub("[^A-Z0-9_]", "", s.upper())


def standard(crop):
    """Dark lettering on a white canvas. Keep horizontal margins and baselines."""
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    w = min(126, max(12, round(gray.shape[1] * 21 / gray.shape[0])))
    result = np.full((24, 128), 255, np.uint8)
    result[1:23, 1:1+w] = cv2.resize(gray, (w, 22), interpolation=cv2.INTER_AREA)
    return result


def transcripts(ocr, images):
    readings = []
    for factor in (1, 1.3, 1.6):
        group = [cv2.resize(im, None, fx=factor, fy=1, interpolation=cv2.INTER_CUBIC)
                 for im in images] if factor != 1 else images
        pred = ocr.text_recognizer(group)[0]
        readings.append([(text(tag), float(score)) for tag, score in pred])
    return list(zip(*readings, strict=True))


def collect(path, destination, ocr, hz=3):
    src = inspect(path)
    clock = time.monotonic()
    candidates = []
    records = []
    seen = set()

    def flush():
        if not candidates:
            return
        guard()
        votes = transcripts(ocr, [crop for tick, crop in candidates])
        for (tick, crop), group in zip(candidates, votes, strict=True):
            labels = Counter(tag for tag, q in group if q >= .87 and 4 <= len(tag) <= 16)
            winner, count = labels.most_common(1)[0] if labels else ("", 0)
            if count < 2:
                winner = ""
            records.append((tick, standard(crop), winner, group))
        candidates.clear()

    for item in frames(src, hz=hz, pulse=guard):
        im = cv2.resize(item.rgb[:, :, ::-1], (1280,720), interpolation=cv2.INTER_CUBIC)
        for _, crop in plates(im):
            sha = hashlib.blake2s(crop.data).digest()
            if sha not in seen:
                seen.add(sha)
                candidates.append((item.pts, crop))
        if len(candidates) >= 48:
            flush()
    flush()
    valid = [r[2] for r in records if r[2]]
    print(src.path.name, "unique", len(records), "accepted", len(valid), "distinct",
          len(set(valid)), "elapsed", round(time.monotonic()-clock, 2), flush=True)
    if records:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as f:
            np.savez_compressed(f, pts=np.array([r[0] for r in records], np.int64),
                                images=np.stack([r[1] for r in records]),
                                labels=np.array([r[2] for r in records], "U16"),
                                names=np.array([[tag for tag,q in r[3]] for r in records], "U32"),
                                confidence=np.array([[q for tag,q in r[3]] for r in records], np.float32),
                                source=np.array(src.path.name))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--video", type=Path, nargs="*")
    cli.add_argument("--hz", type=int, default=3)
    args = cli.parse_args()
    guard()
    cv2.setNumThreads(1)
    from rapidocr_onnxruntime import RapidOCR
    teacher = RapidOCR(use_angle_cls=False, intra_op_num_threads=2, inter_op_num_threads=1)
    files = args.video or (sorted((ROOT/"fc27_cv_analytics/uploads").glob("*.mp4")) +
                           sorted((ROOT/"ACG-DP video clips").glob("0[12]-*half.mp4")))
    for path in files:
        dest = args.out / (path.stem + ".npz")
        if not dest.exists():
            collect(path, dest, teacher, args.hz)
