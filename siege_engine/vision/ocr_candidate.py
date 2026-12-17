"""TensorRT name reader with explicit, stream-owned inference resources."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
from threading import Lock

import numpy as np
import torch

from .ocr_corpus import HELD, sha, strip
from .ocr_ctc import RosterScores
from .ocr_export import load_plan


def _single(position, table, verified, word, accepted):
    if not accepted:
        return None
    tag,q = word
    uid,_ = accepted
    t,x,y,style,marker = position
    if style not in ("badge","platform","caption") or table.get(tag) != uid:
        return None
    registered = tag in verified and style != "caption"
    if not (.90 if registered else .94) <= q <= 1.:
        return None
    kind = "shirt" if style == "caption" else "handle" if registered else "display_name"
    return dict(tick=int(t),x=float(x),y=float(y),uid=int(uid),q=round(q,4),
                kind=kind,votes=1,neural=True,marker=int(marker))


def observations(positions, table, verified, words, proposals):
    """Emit one numeric vote only for a complete, supported, unique transcript."""
    for position, word, accepted in zip(positions, words, proposals, strict=True):
        row = _single(position,table,verified,word,accepted)
        if row is not None:
            yield row


def agreement(position, table, verified, first, second):
    """Two readers of one crop still provide only one exposure.

    At least one complete open transcription must pass all ordinary gates.
    Both independently trained readers must assign that exact account a
    decisive whole-sequence score. A different readable name vetoes the row.
    """
    a,b = first,second
    if not a[2] or not b[2] or a[2][0] != b[2][0]:
        return None
    uid = a[2][0]
    chosen = None
    for (tag,q), accepted, _, scores in (a,b):
        if (not scores or not np.isfinite(scores[0]) or len(scores)>1 and not scores[0]-scores[1]>=3.
                or q>=.80 and table.get(tag,uid)!=uid):
            return None
        row = _single(position,table,verified,(tag,q),accepted)
        if row is None:
            continue
        if row["uid"]!=uid or chosen is not None and tag!=chosen[0]:
            return None
        if chosen is None or row["q"]<chosen[1]["q"]:
            chosen = tag,row
    if chosen is None:
        return None
    tag,row = chosen
    if min(a[3][0],b[3][0]) <= max(-8.,-.6*len(tag)):
        return None
    return row


def confirmed(positions,table,verified,raw):
    """Split the two equal batches after one compact device readout."""
    n = len(positions)
    if len(raw)!=4 or any(len(field)!=2*n for field in raw):
        raise ValueError("Mismatched OCR confirmation batch")
    for i,position in enumerate(positions):
        yield agreement(position,table,verified,tuple(field[i] for field in raw),
                         tuple(field[i+n] for field in raw))


def _package(files):
    """Include the receipts and every asset consumed by load_plan, in order."""
    assets = []
    for weight, directory in zip(files[::2], files[1::2], strict=True):
        assets.extend((weight, weight.with_suffix(".json"), directory / "manifest.json",
                       directory / "ascii37-crnn-v1.onnx", directory / "192x32.engine"))
    return tuple((path.resolve(strict=True), sha(path)) for path in assets)


class CandidateCache:
    """One explicit, immutable TensorRT pair for a worker's extraction stream.

    Only the checked engines survive a job. Each Candidate owns its roster
    and CTC tensors. Bound streams and execution contexts cannot be shared
    across processes or used concurrently.
    """
    def __init__(self):
        self._pid = os.getpid()
        self._lock = Lock()
        self._closed = False
        self._engines = self._stream = self._native = self._package = None

    @contextmanager
    def _exclusive(self):
        if self._pid != os.getpid():
            raise RuntimeError("OCR cache belongs to another process")
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("OCR cache already in use")
        try:
            yield
        finally:
            self._lock.release()

    def _check(self, package, native):
        if self._closed:
            raise RuntimeError("Closed OCR cache")
        if self._package is not None and (package != self._package or native is not self._native):
            raise ValueError("Changed OCR package or runtime")

    def _bind(self, files, native):
        with self._exclusive():
            package = _package(files)
            self._check(package, native)
            return package

    @contextmanager
    def _use(self, files, package, native, *, first):
        with self._exclusive():
            self._check(package, native)
            stream = torch.cuda.current_stream()
            if self._stream is not None and self._stream != stream:
                raise RuntimeError("OCR cache belongs to another CUDA stream")
            if first and _package(files) != package:
                raise ValueError("OCR package changed before use")
            if self._engines is None:
                engines = tuple(load_plan(folder, weight, native=native)
                                for weight, folder in zip(files[::2], files[1::2], strict=True))
                if _package(files) != package:
                    raise ValueError("OCR package changed during loading")
                self._package, self._native, self._stream = package, native, stream
                self._engines = engines
            try:
                yield self._engines
            except BaseException:
                # Do not reuse a possibly incomplete TensorRT enqueue. The
                # next job must begin with a fresh cache and contexts.
                self._closed = True
                raise

    def close(self):
        with self._exclusive():
            self._closed = True
            if self._engines is not None:
                self._stream.synchronize()
                self._engines = self._stream = self._native = None


class Candidate:
    """Load a pinned plan inside the owning extraction stream on first use."""

    def __init__(self, table, verified, files, *, native=None, candidate_cache=None):
        self.table = dict(table)
        self.native = native
        self.verified = set(verified)
        if len(files) not in (2,4):
            raise ValueError("Expected one or two weight and TensorRT plan pairs")
        if candidate_cache is not None and (len(files) != 4 or not isinstance(candidate_cache, CandidateCache)):
            raise ValueError("A CandidateCache requires two TensorRT plans")
        self.weights, self.directory = map(Path,files[:2])
        self.confirmation = tuple(map(Path,files[2:]))
        self.engine = self.secondary = self.scorer = None
        self._cache = candidate_cache
        if self._cache is not None:
            self._files = (self.weights, self.directory, *self.confirmation)
            self._package = self._cache._bind(self._files, self.native)
        seen = set()
        for weight in map(Path,files[::2]):
            receipt = json.loads(weight.with_suffix(".json").read_bytes())
            fingerprint = sha(weight)
            if (receipt.get("model_sha") != fingerprint or receipt.get("version") != 2
                    or receipt["training"]["held"] != sorted(HELD)
                    or not receipt["training"]["unique_train"] or fingerprint in seen):
                raise ValueError("Invalid or duplicate training receipt for private ASCII-37 candidate")
            seen.add(fingerprint)

    def _ready(self):
        if self._cache is not None:
            raise RuntimeError("Shared plans must run under their cache lock")
        if self.engine is None:
            primary = load_plan(self.directory, self.weights,native=self.native)
            if self.confirmation:
                weights, directory = self.confirmation
                self.secondary = load_plan(directory, weights,native=self.native)
            self.scorer = RosterScores(self.table, "cuda")
            self.engine = primary

    @torch.inference_mode()
    def measured(self, positions, images):
        if len(positions) != len(images):
            raise ValueError("Mismatch between positions and images")
        if not len(positions):
            return []
        if self._cache is not None:
            with self._cache._use(self._files, self._package, self.native,
                                  first=self.scorer is None) as engines:
                if self.scorer is None:
                    self.scorer = RosterScores(self.table, "cuda")
                return self._measure(positions, images, *engines)
        self._ready()
        return self._measure(positions, images, self.engine, self.secondary)

    def _measure(self, positions, images, engine, secondary):
        readings = []
        for i in range(0,len(images),64):
            x = torch.from_numpy(images[i:i+64]).to("cuda").permute(0,3,1,2)
            normal = ((235. - x.float()) / 120.).half().contiguous()
            logits = engine(normal)
            batch = positions[i:i+64]
            if secondary is not None:
                raw = self.scorer.recognize(torch.cat((logits,secondary(normal)),dim=0))
                readings.extend(row for row in confirmed(batch,self.table,self.verified,raw) if row is not None)
            else:
                words, accepted, _, _ = self.scorer.recognize(logits)
                readings.extend(observations(batch, self.table, self.verified, words, accepted))
        return readings

    def __call__(self, positions, crops):
        return self.measured(positions, np.stack([strip(im) for im in crops]))
