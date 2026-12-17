"""Source and image integrity for ASCII-37 training and whole-fixture evaluation."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

import cv2
import numpy as np

from .ocr_corpus import HELD, SHAPE, read, sha


@dataclass
class Shard:
    mid: str
    receipt: str
    meta: dict
    images: np.ndarray
    names: np.ndarray
    confidence: np.ndarray
    ids: tuple[str, ...]
    styles: np.ndarray | None = None
    ticks: np.ndarray | None = None

    def rgb(self, index):
        image = self.images[index]
        if image.shape == SHAPE:
            return image
        # Older archives retain the already resized, grayscale 24x128 strip.
        # Do not distort its lettering to fill an unrelated aspect ratio.
        result = np.full(SHAPE, 255, np.uint8)
        result[:, :171] = cv2.resize(image, (171, 32), interpolation=cv2.INTER_CUBIC)[:, :, None]
        return result

    def gray(self, index):
        image = self.images[index]
        if image.ndim == 2:
            return image
        from .ocr_examples import standard
        return standard(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY))


def _make(mid, digest, header, images, names, confidence, styles=None, ticks=None):
    n = len(images)
    if (images.dtype != np.uint8 or tuple(images.shape[1:]) not in (SHAPE, (24, 128))
            or names.shape != (n, 3) or confidence.shape != (n, 3)
            or not np.isfinite(confidence).all() or not (confidence >= 0).all()
            or not (confidence <= 1).all() or names.dtype.kind != "U"
            or any(not re.fullmatch(r"[A-Z0-9_]*", str(name)) for name in names.flat)):
        raise ValueError(f"Corrupt OCR teacher data for {mid}")
    keys = tuple(hashlib.sha256(img.tobytes()).hexdigest() for img in images)
    return Shard(str(mid),digest,header,images,names,confidence,keys,styles,ticks)


def load(path):
    path = Path(path)
    if path.is_dir():
        header, data = read(path)
        return _make(header["mid"], sha(path / "strips.npz"), header,
                     data["images"], data["names"], data["confidence"], data["style"], data["tick"])
    if path.suffix != ".npz" or not path.stem.isdecimal():
        raise ValueError("A legacy shard must carry its fixture number")
    with np.load(path, allow_pickle=False) as data:
        if data["pts"].shape != (len(data["images"]),):
            raise ValueError("Corrupt legacy OCR clock")
        return _make(path.stem, sha(path), {"version": 0}, data["images"], data["names"],
                     data["confidence"])


def measured(folder):
    """Rejoin a recognition timing sample to its exact benchmark and exposure clock."""
    from .observations import Observations
    folder = Path(folder)
    header, data = read(folder)
    result = json.loads((folder.parent / "result.json").read_bytes())
    mid = header["mid"]
    sensor = folder.parent / f"{mid}-0.npz"
    obs = Observations.load(sensor)
    run = result["runs"][0]
    digest = sha(folder / "strips.npz")
    ticks = data["tick"]
    valid = (result.get("ocr_corpus") == dict(header=header, digest=digest)
             and result["source"] == header["source_sha"] and result["match"] == mid
             and str(result["vod"]) == str(obs.meta["vod"]) == header["vod"]
             and obs.meta["match_id"] == mid and obs.meta["start_us"] == header["start_us"]
             and obs.meta["clock"] == "presentation" and obs.meta["timebase"] == header["timebase"]
             and header["clock_sha"] == hashlib.sha256(obs.pts.tobytes()).hexdigest()
             and len(obs.live) == header["ticks"] == round(6 * result["seconds"])
             and 0 < header["live"] == int(obs.live.sum()) == run["live_ticks"]
             and run["ocr_crops"] == obs.meta["ocr_crops"]
             and run.get("extra_crops",0) == obs.meta.get("extra_crops",0)
             and run["ocr_crops"] + run.get("extra_crops",0) == len(ticks) + header["excluded"]
             and run["clock_qualified"] == obs.meta["board"]["qualified"]
             and np.array_equal(obs.pts[2::5][ticks],data["pts"]) and obs.live[ticks].all())
    if not valid:
        raise ValueError("Unbound OCR benchmark, exposure time or visibility")
    if not len(ticks) or data["paired"].all():
        raise ValueError("Timing requires measured primary crops")
    shard = _make(mid,digest,header,data["images"],data["names"],data["confidence"],data["style"],data["tick"])
    return shard, data, dict(sensor_sha=sha(sensor), source_sha=header["source_sha"],
                             clock_sha=header["clock_sha"], clock_qualified=run["clock_qualified"],
                             seconds=result["seconds"], excluded=header["excluded"])


def sources(public, captures=()):
    paths = sorted(p for p in Path(public).glob("*.npz") if p.stem.isdecimal())
    paths.extend(Path(p) for p in captures)
    if not paths:
        raise ValueError("No fixture-bound OCR data")
    return [load(path) for path in paths]


def teacher(votes, confidence):
    """Three-stretch teacher consensus, independent of the roster."""
    groups = Counter(str(name) for name, q in zip(votes, confidence, strict=True) if name and q >= .63)
    if groups and groups.most_common(1)[0][1] >= 2:
        return groups.most_common(1)[0][0]
    return str(votes[int(np.argmax(confidence))])


def weak(votes, confidence):
    """Training only. Require agreement of at least two complete readings."""
    names = Counter(str(s) for s, q in zip(votes, confidence, strict=True)
                    if q >= .63 and 4 <= len(s) <= 16 and not s.isdigit())
    if not names:
        return None
    name, n = names.most_common(1)[0]
    return name if n >= 2 else None


def account(votes, confidence, table):
    """Reproduce the CPU three-stretch baseline without forcing an account."""
    ids = {table[s] for s, q in zip(votes, confidence, strict=True) if q >= .8 and s in table}
    return next(iter(ids)) if len(ids) == 1 else None


def audit(shards, held=HELD):
    hold = set(map(str, held))
    fixtures = {s.mid for s in shards}
    if not hold or not hold <= fixtures:
        raise ValueError("Required whole-fixture holdout is missing")
    files = set()
    seen = [set(), set()]
    clocks = [set(), set()]
    receipts = [set(), set()]
    result = []
    for shard in shards:
        part = int(shard.mid in hold)
        if shard.receipt in files:
            raise ValueError("Repeated OCR source file")
        files.add(shard.receipt)
        seen[part].update(shard.ids)
        meta = shard.meta
        if meta["version"] == 1:
            clocks[part].add(str(meta["vod"]))
            receipts[part].add(meta["source_sha"])
        result.append(dict(fixture=int(shard.mid), sha=shard.receipt, count=len(shard.images),
                           unique=len(set(shard.ids)), held=bool(part), format=meta["version"],
                           weak=sum(weak(s, q) is not None for s, q in zip(shard.names, shard.confidence))))
    if seen[0] & seen[1] or clocks[0] & clocks[1] or receipts[0] & receipts[1]:
        raise ValueError("Image, source bytes or VOD crosses the held-out boundary")
    return dict(files=result, total=sum(r["count"] for r in result),
                unique_train=len(seen[0]), unique_held=len(seen[1]), held=sorted(hold),
                legacy_partial=any(s.meta["version"] == 0 for s in shards),
                source_join_complete=all(s.meta["version"] == 1 for s in shards))


def training(shards, held=HELD):
    """Never collapse two independent crops just because the user ID agrees."""
    held = set(map(str, held))
    audit(shards, held)
    seen = set()
    for shard in shards:
        if shard.mid in held:
            continue
        for i, key in enumerate(shard.ids):
            target = weak(shard.names[i], shard.confidence[i])
            if not target or key in seen:
                continue
            seen.add(key)
            yield shard.rgb(i), target
