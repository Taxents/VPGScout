"""Private, opt-in ASCII-37 training strips. No full images or source files.

Only the benchmark constructs a Capture. A production NameReader never writes
crops. Each new shard binds the measured clock to the source and fixture, and
records the original teacher's three predictions before any roster lookup.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import cv2
import numpy as np


SHAPE = (32, 192, 3)
HELD = ("1654178", "1664557")
STRETCH = (1., 1.3, 1.6)
STYLE = {"badge": 1, "platform": 2, "caption": 3}
_SHA = re.compile(r"[0-9a-f]{64}")
_MISSING = np.iinfo(np.int64).min


def sha(path):
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def strip(image):
    """Preserve aspect ratio and margins. Input BGR, result RGB on white."""
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if (image.ndim != 3 or image.shape[-1] != 3 or image.dtype != np.uint8
            or not 1 <= image.shape[0] <= 128 or not 1 <= image.shape[1] <= 1024):
        raise ValueError("Expected a bounded nameplate strip")
    width = min(188, max(12, round(28 * image.shape[1] / image.shape[0])))
    canvas = np.full(SHAPE, 255, np.uint8)
    canvas[2:30, 2:width+2] = cv2.resize(image, (width, 28), interpolation=cv2.INTER_AREA)[:, :, ::-1]
    return canvas


def _check(ok):
    if not ok:
        raise ValueError("Incomplete or unbound OCR corpus")


class Capture:
    """Single-worker callback. Finish only after the reader drains its worker."""

    def __init__(self, directory, *, mid, vod, start_us, source_sha, roster_sha):
        _check(type(mid) is int and mid > 0 and str(vod) and start_us >= 0
               and _SHA.fullmatch(source_sha) and _SHA.fullmatch(roster_sha))
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.header = dict(version=1, mid=mid, vod=str(vod), start_us=int(start_us),
                           source_sha=source_sha, roster_sha=roster_sha, stretch=list(STRETCH))
        self.rows = []
        self.done = False

    def record(self, positions, crops, votes, *, paired=False):
        if self.done:
            raise RuntimeError("Completed OCR capture")
        for (t, x, y, style, marker), image, result in zip(positions, crops, votes, strict=True):
            _check(len(result) == 3 and style in STYLE and 0 <= x < 960 and 0 <= y < 540
                   and 0 <= marker < 32 and 0 <= t < 100_000)
            labels, confidence = zip(*result, strict=True)
            _check(all(re.fullmatch(r"[A-Z0-9_]*", tag) for tag in labels)
                   and all(0 <= q <= 1 for q in confidence))
            self.rows.append((int(t), float(x), float(y), STYLE[style], int(marker), bool(paired),
                              strip(image), labels, confidence))

    def finish(self, obs):
        if self.done:
            raise RuntimeError("Completed OCR capture")
        meta = obs.meta
        n = len(obs.live)
        _check(self.header["mid"] == meta["match_id"] and self.header["vod"] == str(meta["vod"])
               and self.header["start_us"] == meta["start_us"] and len(obs.pts) == n * 5)
        _check(all(t < n for t, *_ in self.rows))
        pts = obs.pts[2::5]
        rows = [r for r in self.rows if obs.live[r[0]] and pts[r[0]] != _MISSING]
        ticks = np.asarray([r[0] for r in rows], dtype=np.int32)
        joined = dict(tick=ticks, pts=pts[ticks],
                      xy=np.asarray([r[1:3] for r in rows], np.float32).reshape(-1, 2),
                      style=np.asarray([r[3] for r in rows], np.uint8),
                      marker=np.asarray([r[4] for r in rows], np.uint8),
                      paired=np.asarray([r[5] for r in rows], bool),
                      images=np.asarray([r[6] for r in rows], np.uint8).reshape(-1, *SHAPE),
                      names=np.asarray([r[7] for r in rows], dtype=str).reshape(-1, 3),
                      confidence=np.asarray([r[8] for r in rows], np.float32).reshape(-1, 3))
        header = dict(self.header, timebase=list(meta["timebase"]), count=len(rows),
                      ticks=n, live=int(obs.live.sum()), excluded=len(self.rows)-len(rows),
                      clock_sha=hashlib.sha256(obs.pts.tobytes()).hexdigest())
        target = self.directory / "strips.npz"
        with target.open("xb") as file:
            np.savez_compressed(file, meta=json.dumps(header, sort_keys=True), **joined)
        receipt = dict(header=header, digest=sha(target))
        with (self.directory / "receipt.json").open("x", encoding="utf-8") as file:
            json.dump(receipt, file, sort_keys=True, indent=2)
        self.rows.clear()
        self.done = True
        return receipt


def read(directory):
    folder = Path(directory)
    receipt = json.loads((folder / "receipt.json").read_bytes())
    path = folder / "strips.npz"
    _check(sha(path) == receipt["digest"])
    with np.load(path, allow_pickle=False) as archive:
        header = json.loads(str(archive["meta"]))
        data = {k: archive[k] for k in archive.files if k != "meta"}
    n = header["count"]
    _check(header == receipt["header"] and header["version"] == 1
           and header["stretch"] == list(STRETCH)
           and all(_SHA.fullmatch(header[k]) for k in ("source_sha","roster_sha","clock_sha"))
           and type(header["mid"]) is int and header["mid"] > 0 and header["vod"]
           and 0 <= header["live"] <= header["ticks"] <= 100_000 and header["start_us"] >= 0
           and 0 <= n <= 100_000 and header["excluded"] >= 0
           and set(data) == {"images","tick","pts","names","confidence","style","marker","xy","paired"}
           and all(data[k].shape == (n,) and data[k].dtype == dtype
                   for k,dtype in (("tick",np.int32),("pts",np.int64),("marker",np.uint8),
                                   ("style",np.uint8),("paired",np.bool_)))
           and data["images"].shape == (n, *SHAPE) and data["images"].dtype == np.uint8
           and data["names"].shape == data["confidence"].shape == (n, 3)
           and data["names"].dtype.kind == "U" and data["confidence"].dtype == np.float32
           and data["xy"].dtype == np.float32 and (data["marker"] < 32).all()
           and data["xy"].shape == (n, 2) and (data["xy"] >= 0).all()
           and (data["xy"] < np.array([960, 540])).all()
           and (data["tick"] >= 0).all() and (data["tick"] < header["ticks"]).all()
           and (data["pts"] != _MISSING).all() and (data["confidence"] >= 0).all()
           and (data["confidence"] <= 1).all() and np.isin(data["style"], list(STYLE.values())).all())
    return header, data
