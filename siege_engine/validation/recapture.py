"""Receipt-bound numerical inputs for the legacy exposure replay study.

Both an independently pinned source manifest and the capture receipt are
required. A filename, nearest clock tick or equal count is insufficient.
This module cannot publish a report or change an existing identity.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from ..scouting.archive_exposure import _digest, _roster
from ..vision.observations import Observations
from ..vision import ocr_corpus


@dataclass(frozen=True)
class Capture:
    receipt_sha: str
    receipt: dict
    observations: Observations
    crops: dict


def _check(ok, reason):
    if not ok:
        raise ValueError(f"Unbound recapture input ({reason})")


def _json(path, expected):
    _check(path.stat().st_size<=1<<20, "receipt size")
    raw = path.read_bytes()
    _check(hashlib.sha256(raw).hexdigest()==expected, "receipt digest")
    return json.loads(raw)


def _clock(receipt, obs):
    meta = obs.meta
    spec = receipt["spec"]
    scale,base = receipt["timebase"]
    start,end = receipt["origin_pts"],receipt["end_pts"]
    first = receipt["video_origin_pts"]
    _check(all(type(z) is int for z in (scale,base,start,end,first)) and
           0<scale<=base<=10**9 and first<=start<end, "timebase")
    n = spec["count"]
    duration = (2*(end-start)*6*scale+base)//(2*base)
    offset = receipt["video_origin_us"]+(2*(start-first)*scale*1_000_000+base)//(2*base)
    _check(meta["clock"]=="presentation" and len(obs.live)==duration==n and
           meta["timebase"]==receipt["timebase"] and meta["origin_pts"]==start and
           meta["end_pts"]==end and offset==receipt["actual_start_us"] and
           abs(offset-receipt["start_us"])<20 and
           round(spec["start"]*1_000_000)==receipt["start_us"]==meta["start_us"], "origin")
    pts = obs.pts
    present = pts!=np.iinfo(np.int64).min
    measured = pts[present]
    _check(pts.shape==(5*n,) and pts.dtype==np.int64 and len(measured)>0 and
           meta["missing_pts"]==receipt["missing"]==int((~present).sum()) and
           measured[0]>=start and measured[-1]<end and np.all(measured[1:]>measured[:-1]) and
           hashlib.sha256(pts.tobytes()).hexdigest()==receipt["clock_sha"], "presentation clock")
    # The reader applies a bounded phase correction at 29.97 Hz. Replaying
    # the exact reader rule distinguishes its genuine timestamp jitter from
    # a gap filled by a measured frame belonging to some other time.
    from ..vision.decoder import Source, grid_tick
    rate,unit = receipt["rate"]
    _check(type(rate) is int and type(unit) is int and 0<rate<=10**7 and 0<unit<=10**7,
           "recording rate")
    source = Source(Path(),0,*receipt["resolution"],scale,base,first,end,rate,unit,"")
    previous = None
    for cell,stamp in zip(np.flatnonzero(present).tolist(),measured.tolist(),strict=True):
        _check(grid_tick(source,stamp,30,start,previous)==cell, "source frame index")
        previous = cell


def _corpus(receipt, obs, header, crops):
    meta = obs.meta
    spec = receipt["spec"]
    ticks = crops["tick"]
    _check(header["mid"]==spec["fixture"] and header["vod"]==spec["vod"] and
           all(header[k]==receipt[k] for k in ("start_us","source_sha","roster_sha","timebase","clock_sha"))
           and header["ticks"]==spec["count"] and header["live"]==receipt["live"] and
           header["count"]==len(ticks)==receipt["ocr_count"] and
           header["count"]+header["excluded"]==meta["ocr_crops"]+meta.get("extra_crops",0) and
           np.array_equal(obs.pts[2::5][ticks],crops["pts"]) and obs.live[ticks].all() and
           np.array_equal(crops["paired"],ticks%2==1), "OCR exposures")


def load(folder, ctx, manifest, *, manifest_sha, receipt_sha):
    """Read only checksummed data matched to the original 22 participants."""
    folder = Path(folder)
    specs = _json(Path(manifest),manifest_sha)
    receipt = _json(folder/"receipt.json",receipt_sha)
    mid = ctx["mid"]
    spec = receipt["spec"]
    members = [r for r in specs if r["fixture"]==mid]
    original = {k:spec[k] for k in ("fixture","vod","fps","count","start")}
    _check(members==[spec] and receipt["manifest_archive_sha"]==manifest_sha and
           spec["source_sha"]==_digest(original) and spec["fps"]==6 and
           spec["duration"]==spec["count"]/6 and type(spec["count"]) is int and
           0<spec["count"]<=100_000 and spec["vod"].isascii() and spec["vod"].isdecimal() and
           spec["lineup_sha"]==_digest(_roster(ctx)) and ctx["sha"]==receipt["roster_sha"] and
           len(ctx["roster"])==len({p[0] for p in ctx["roster"]})==22 and
           all(sum(p[2]==side for p in ctx["roster"])==11 for side in ctx["teams"]), "fixture")
    label = re.fullmatch(r"ocr-([0-9a-f]{10})",receipt["corpus"])
    _check(label is not None and receipt["observations"]==f"{mid}-{label[1]}.npz", "asset name")
    path = folder/receipt["observations"]
    corpus = folder/receipt["corpus"]
    for item in (path,corpus/"receipt.json",corpus/"strips.npz"):
        _check(item.resolve().is_relative_to(folder.resolve()), "asset location")
    _check(ocr_corpus.sha(path)==receipt["measurements_sha"] and
           ocr_corpus.sha(corpus/"strips.npz")==receipt["ocr_sha"], "asset digest")
    obs = Observations.load(path)
    meta = obs.meta
    n = spec["count"]
    _check(meta["match_id"]==mid and meta["vod"]==spec["vod"] and obs.bodies.shape==(n,32,7)
           and obs.bodies.dtype==np.float32 and np.isfinite(obs.bodies).all()
           and (obs.bodies>=0).all() and
           (obs.bodies<=np.array([960,540,540,1,255,255,255])).all()
           and obs.live.shape==obs.cut.shape==(n,) and obs.live.dtype==obs.cut.dtype==np.bool_
           and 0<receipt["live"]==meta["live_ticks"]==int(obs.live.sum())
           and receipt["ocr_reads"]==meta["ocr_reads"]==len(obs.reads)
           and receipt["board_qualified"]==meta["board"]["qualified"]
           and receipt["layout"]==meta["layout"] and receipt["reader"]==meta["radar_reader"]
           and receipt["resolution"]==[meta["width"],meta["height"]], "sensor")
    _clock(receipt,obs)
    header,crops = ocr_corpus.read(corpus)
    _corpus(receipt,obs,header,crops)
    return Capture(receipt_sha,receipt,obs,crops)
