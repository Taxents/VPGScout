"""Conservative replay of independent pitch and HUD measurements.

No inferred bridge creates a player identity. Corrections can fill holes in
the anonymous replay, but never displace a verified track, change the match
clock, or make a previous game action eligible for an individual credit.
"""
from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path

import numpy as np

from . import anonymous, smoother
from .combine import compatible, merge
from .solver import enrich, solve
from .timeline import AIR, CUT, PHASE, RESTART, STOP

RULE = "bounded-replay-v3"


def temporal(obs, peaks):
    """Use a second shape detector, with colour fallback when a team is absent."""
    if len(peaks) != len(obs.live) or peaks.shape[1] < 32 or peaks.shape[2] < 5:
        raise ValueError("Temporal HUD clock mismatch")
    radar = np.zeros_like(obs.radar)
    count = min(peaks.shape[1], radar.shape[1])
    radar[:,:count] = peaks[:,:count,:5]
    # The white marker reader can lose all opponent triangles. Determine
    # fallback locally, rather than deciding by the whole match's average.
    support = (peaks[:,:,3] > 150).sum(1) >= 5
    totals = np.r_[0, np.cumsum(support)]
    end = np.arange(1, len(support)+1)
    start = np.maximum(0, end-30)
    weak = (totals[end] - totals[start])*10 < (end-start)
    if weak.any():
        classic = obs.radar[weak]
        extra = np.where(classic[:,:,3:4]>170, classic, 0)
        order = np.argsort(-extra[:,:,3].astype(np.int16), axis=1, kind="stable")[:,:16]
        radar[weak,32:] = np.take_along_axis(extra,order[:,:,None],axis=1)
    return replace(obs, radar=radar)


def measurements(db, source, baseline, *, pulse=lambda:None):
    """Load verified original sensor blocks without reading or retaining a VOD."""
    from siege_ai_v2.recovery_signals import load
    from siege_engine.vision.observations import legacy
    data = json.loads((Path(source)/"timeline.json").read_bytes())
    proof = data.get("scouting_provenance") or {}
    if (data["id"] != baseline.meta["match_id"] or data["fps"] != 6
            or len(data["frames"]) != len(baseline.pts)
            or not np.array_equal([bool(f["live"]) for f in data["frames"]], baseline.live)
            or not proof.get("signals") or not proof.get("camera_blocks")):
        raise ValueError("Recording not bound to the verified timeline")
    pulse()
    signals = load(Path(db), data, include_radar=True, source=source)
    if not signals or signals["checksum"] != proof["signals"]:
        raise ValueError("Different HUD capture")
    obs = legacy(source, baseline, pulse)
    radar = np.zeros((len(obs.live),56,5), np.uint8)
    for i, row in enumerate(signals["radar"]):
        radar[i,:len(row)] = row[:,:5]
    return obs, radar


def _discard(candidate, base, mask):
    """Roll back proposals only. Preserve measurements, proof and cut flags."""
    if not mask.any():
        return
    for field in ("xy","source","sigma"):
        getattr(candidate,field)[mask] = getattr(base,field)[mask]
    ball = mask[:,22]
    candidate.z[ball] = base.z[ball]
    candidate.flags[ball] = (candidate.flags[ball] & (255-AIR)) | (base.flags[ball] & AIR)
    repairs = list(base.repairs)
    for slot,a,b,left,right,method in candidate.repairs[len(base.repairs):]:
        for first,last in smoother.runs(~mask[a:b,slot]):
            repairs.append([slot,int(a+first),int(a+last),left,right,method])
    candidate.repairs = repairs


def stable(base, candidate):
    """Constrain edits to existing holes and remove isolated flashes of support."""
    compatible(base, candidate)
    fixed = base.supported
    added = candidate.supported & ~fixed
    keep_depth = ~added[:, 22]
    if (not np.array_equal(base.pts, candidate.pts)
            or not np.array_equal(base.flags & (255-AIR), candidate.flags & (255-AIR))
            or not np.array_equal(base.camera, candidate.camera, equal_nan=True)
            or not np.array_equal(base.yaw, candidate.yaw)
            or not np.array_equal(base.xy[fixed], candidate.xy[fixed])
            or not np.array_equal(base.source[fixed], candidate.source[fixed])
            or not np.array_equal(base.sigma[fixed], candidate.sigma[fixed])
            or not np.array_equal(base.z[keep_depth], candidate.z[keep_depth], equal_nan=True)
            or not np.array_equal(base.flags[keep_depth] & AIR, candidate.flags[keep_depth] & AIR)
            or not np.array_equal(base.direct, candidate.direct)):
        raise ValueError("Repair moved a verified observation")
    # Avoid bridging between stoppages, restarts or distinct phases. Also
    # reject paths that would put a second body on a teammate's feet.
    omit = np.zeros_like(added)
    phase = base.flags & (STOP|RESTART|PHASE)
    for j in range(23):
        for a,b in smoother.runs(added[:,j]):
            lo,hi = max(0,a-1), min(len(phase),b+1)
            if np.any(phase[lo+1:hi] != phase[lo:hi-1]):
                omit[a:b,j] = True
            if j == 22 and (base.disputes[lo:hi] & (1 << 22)).any():
                omit[a:b, j] = True
            if j < 22:
                team = np.arange(11*(j//11),11*(j//11+1))
                team = team[team != j]
                proximity = np.linalg.norm(candidate.xy[a:b,team]-candidate.xy[a:b,j,None,:],axis=2)
                if ((proximity<.85) & fixed[a:b,team]).any():
                    omit[a:b,j] = True
    _discard(candidate, base, omit)
    added = candidate.supported & ~fixed
    remaining = base.live & ~candidate.supported.all(1)
    flashes = []
    for a,b in smoother.runs(base.live & ~fixed.all(1) & ~remaining):
        if a and b<len(remaining) and remaining[a-1] and remaining[b]:
            flashes.append((b-a,a,b))
    # Prefer closing an outage at either edge. A short successful interval
    # surrounded by missing data can otherwise add a distracting interruption.
    excess = candidate.summary()["interruptions"] - base.summary()["interruptions"]
    if excess>0:
        reject = np.zeros_like(added)
        for _,a,b in sorted(flashes)[:excess]:
            reject[a:b] = added[a:b]
        _discard(candidate,base,reject)
    disputed = (candidate.supported & ~fixed).astype(np.uint32)
    candidate.disputes[:] = base.disputes | np.bitwise_or.reduce(
        disputed << np.arange(23,dtype=np.uint32), axis=1)
    candidate.flags[:] = base.flags | (candidate.flags & AIR)
    old, new = base.summary(), candidate.validate().summary()
    for k in ("interruptions", "longest", "missing", "player_jumps", "ball_jumps"):
        if new[k] > old[k]:
            raise ValueError(f"Unstable reconstruction on {k}")
    return candidate


def reconstruct(base, obs, peaks, *, pulse=lambda:None, alternate=None):
    """A second independent solve, then a constrained merge in the original slot space."""
    if (obs.meta.get("vod")!=base.meta.get("vod") or obs.meta.get("start_us")!=base.meta.get("start_us")):
        raise ValueError("Incompatible recording")
    candidate = enrich(base,obs,pulse=pulse)
    if alternate is None:
        alternate,_ = solve(temporal(obs,peaks),pulse=pulse)
    pulse()
    merge(candidate,alternate)
    smoother.bridge(candidate)
    # A stoppage cannot act as an interpolation endpoint.
    phase = base.flags & (STOP|RESTART|PHASE)
    candidate.flags[1:] |= np.where(phase[1:]!=phase[:-1],CUT,0).astype(np.uint8)
    anonymous.complete(candidate)
    candidate.flags[:] = base.flags | (candidate.flags & AIR)
    pulse()
    result = stable(base,candidate)
    result.meta["repair"] = RULE
    return result
