"""Short, local shoulder-marker evidence after a measured registered handle.

The complete handle must be visible on this very fragment. A colour can veto
or corroborate the body, but it never chooses a participant. Only additional
direct exposures with their own independent radar witness may be returned.
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from siege_engine.tracking.ball import ground
from .attribution import Cue, directions
from .side_evidence import _raw_side


def _distance(x):
    return np.sqrt(np.sum(x*x, axis=-1))


def _anchors(track, obs, groups, matches, assigned, clubs, orientation, keepers, valid):
    """Separate previous multi-read calibrations from a local singleton."""
    allowed = {(c.tick, c.slot, c.uid) for c in assigned if c.direct and c.kind == "handle"}
    occupied = {int(groups[c.tick, c.slot]) for c in assigned}
    counts = Counter(int(groups[c.tick, c.slot]) for c, _, _ in matches)
    training = defaultdict(list)
    local = []
    for c, k, row in matches:
        t, j, u = c.tick, c.slot, c.uid
        if (not c.direct or c.kind != "handle" or row.get("neural") is not True
                or row.get("paired") or row.get("conflict") or not .94 <= row["q"] <= 1.
                or u in keepers or u not in clubs or clubs[u] ^ orientation != j // 11
                or t % 2 or not valid[t]):
            continue
        x, y, colour, prob = obs.markers[t,k,:4]
        if (not 4 <= colour <= 14 or row.get("marker",colour) != colour
                or not .73 <= prob <= 1. or abs(x-row["x"]) > 3
                or not 6 <= y-row["y"] <= 15):
            continue
        f = int(groups[t,j])
        if f < 0:
            continue
        if (t,j,u) in allowed:
            training[u].append((t,k,j,f))
        elif counts[f] == 1 and f not in occupied:
            local.append((t,k,j,f,u))
    return [(t,k,j,f,u,training[u]) for t,k,j,f,u in local if len(training[u]) >= 6]


def _geometry(track, obs, groups, t, k, direct, supported):
    """Reacquire the actual body independently at every shoulder measurement."""
    marker = obs.markers[t,k]
    b = obs.bodies[t,k]
    pose = track.pose(t)
    h = b[:,1]-b[:,2]-marker[:,1]
    good = ((marker[:,3] >= .73) & (marker[:,3] <= 1.) & (marker[:,2] >= 4)
            & (marker[:,2] <= 14) & (np.ptp(marker[:,4:7], axis=1) >= 55)
            & (b[:,3] >= .64) & (b[:,3] <= 1.) & (abs(b[:,0]-marker[:,0]) <= 8)
            & (h >= 1) & (h <= 21) & np.isfinite(pose).all(1) & (pose[:,3] >= 0)
            & (pose[:,3] <= 1.30))
    heads = obs.bodies[t]
    dx = abs(heads[:,:,0]-marker[:,None,0])
    dy = heads[:,:,1]-heads[:,:,2]-marker[:,None,1]
    good &= (((heads[:,:,3] >= .56) & (dx < 14) & (dy >= 0) & (dy <= 23)).sum(1) == 1)
    result = np.full(len(t), -1, np.int32)
    sides = np.full(len(t), -1, np.int8)
    i = np.flatnonzero(good)
    if len(i):
        ts, ks = t[i], k[i]
        p = ground(b[i,:2], pose[i])
        d = _distance(track.xy[ts,:22]-p[:,None])
        d[~supported[ts,:22] | ~np.isfinite(d)] = np.inf
        slot = d.argmin(1)
        first, other = np.partition(d, 1, axis=1)[:,:2].T
        ok = ((first <= 1.5) & (first+1.1 <= other) & direct[ts,slot]
              & (groups[ts,slot] >= 0))
        result[i[ok]] = slot[ok]
        sides[i[ok]] = _raw_side(track, obs, ts[ok], ks[ok], calibration=False)
    return result, sides


def _profile(track, obs, groups, training, target, direct, supported):
    """Require independent registered observations on each side of the test time."""
    choices = [(t,k,j,f) for t,k,j,f in training if abs(target-t) >= 240]
    if len(choices) < 6:
        return
    t, k, j, f = np.asarray(choices).T
    slots, sides = _geometry(track, obs, groups, t, k, direct, supported)
    good = (slots == j) & ((sides < 0) | (sides == j // 11))
    if good.sum() < 6:
        return
    bgr = obs.markers[t,k,4:7]
    centre = np.median(bgr[good], axis=0)
    inside = good & (_distance(bgr-centre) <= 24.)
    exposures = np.sort(t[inside])
    if (inside.sum() < max(6, .8*good.sum())
            or not np.any((exposures >= exposures[0]+180) & (exposures <= exposures[-1]-180))
            or len(set(f[inside])) < 3 or (inside & (sides >= 0)).sum() < 3
            or not t[inside].min() < target < t[inside].max()):
        return
    return np.median(bgr[inside], axis=0), int(inside.sum())


def _signature(track, obs, groups, samples, centre, side, direct, supported):
    """Veto distinct simultaneous pointers, opposing appearances and jumps."""
    t, k, colours = samples
    close = _distance(colours-centre) <= 26.
    t, k = t[close], k[close]
    if len(t) < 100:
        return False
    # np.nonzero enumerates rows in chronological order. Compare the full
    # spread, as several near-duplicates could otherwise disguise two arrows.
    raw = obs.markers[t,k,:2]
    starts = np.r_[0, np.flatnonzero(np.diff(t))+1]
    spread = np.maximum.reduceat(raw, starts, axis=0)-np.minimum.reduceat(raw, starts, axis=0)
    if np.any(spread > 4):
        return False
    single = np.diff(np.r_[starts, len(t)]) == 1
    t, k = t[starts[single]], k[starts[single]]
    slot, radar = _geometry(track, obs, groups, t, k, direct, supported)
    isolated = (slot >= 0) & (slot // 11 == radar)
    if isolated.sum() < 100 or np.any(isolated & (radar != side)):
        return False
    at, j = t[isolated], slot[isolated]
    dt = np.diff(at)
    gap = _distance(np.diff(track.xy[at,j], axis=0))
    shot = np.cumsum(track.boundaries | obs.cut)
    return not np.any((dt <= 3) & (np.diff(shot[at]) == 0) & (gap > 3.5*dt))


def _window(track, obs, groups, seed, centre, direct, supported):
    """An uninterrupted pointer has one measurement per frame, even in crowds."""
    first = max(0, seed-6)
    roi = obs.markers[first:seed+7]
    near = (roi[:,:,3] >= .62) & (_distance(roi[:,:,4:7]-centre) <= 26.)
    t, k = np.nonzero(near & (near.sum(1)[:,None] == 1))
    ok = _distance(roi[t,k,4:7]-centre) <= 20.
    t, k = t[ok]+first, k[ok]
    if len(t) < 4:
        return {}
    slots, radar = _geometry(track, obs, groups, t, k, direct, supported)
    return {int(t[i]): (int(slots[i]), int(k[i]), int(radar[i]))
            for i in np.flatnonzero(slots >= 0)}


def _contrary(obs, series, u, first, last):
    """A rejected or paired competing read must still veto a local transfer."""
    for row in obs.reads:
        t = row["tick"]
        if first <= t <= last and t in series:
            x, y = obs.markers[t,series[t][1],:2]
            close = abs(x-row["x"]) <= 8 and 3 <= y-row["y"] <= 40
            if (close and (row["uid"] != u or row.get("conflict"))) or (
                    row["uid"] == u and not close):
                return True
    return False


def _local(track, obs, groups, seed, j, f, u, series, signs, valid):
    """Stop at the very first missing shoulder, body, clock or continuity break."""
    numerator, denominator = track.meta["timebase"]
    scale = 6*numerator/denominator
    answer = []
    for step in (1,-1):
        previous = seed
        run = []
        for offset in range(1,7):
            t = seed+step*offset
            if (t not in series or not valid[t] or signs[t] != signs[seed] or not signs[t]
                    or groups[t,j] != f or series[t][0] != j or series[t][2] == 1-j//11
                    or not .6 <= step*(int(track.pts[t])-int(track.pts[previous]))*scale <= 1.4):
                break
            mark = obs.markers[t,series[t][1]]
            before = obs.markers[previous,series[previous][1]]
            if (_distance(mark[:2]-before[:2]) > 52. or _distance(mark[4:7]-before[4:7]) > 36.
                    or _distance(track.xy[t,j]-track.xy[previous,j]) > 2.75):
                break
            previous = t
            if series[t][2] < 0:
                if run:
                    break
                continue
            run.append(t)
        if len(run) >= 3 and not _contrary(obs, series, u, min(seed,run[-1]), max(seed,run[-1])):
            answer.extend(Cue(j,u,t,"verified_marker",.77,False) for t in run)
    return answer


def extend(track, obs, groups, matches, assigned, clubs, orientation, keepers):
    """Supply measured secondary points on otherwise unnamed fragments only."""
    if (obs.markers is None or orientation not in (0,1) or not assigned or len(matches) < 7
            or len(obs.live) != len(track.pts) or len(obs.pts) != len(track.pts)*5
            or any(k not in obs.meta or track.meta.get(k) != obs.meta.get(k) for k in ("match_id","timebase"))
            or any(k in obs.meta and track.meta.get(k) != obs.meta[k] for k in ("vod","start_us"))):
        return [], []
    timebase = track.meta.get("timebase", ())
    if len(timebase) != 2 or any(x <= 0 for x in timebase):
        return [], []
    valid = (track.live & obs.live & ~track.blocked & ~track.boundaries & ~obs.cut
             & (obs.pts[2::5] == track.pts) & (track.pts != np.iinfo(np.int64).min))
    seeds = _anchors(track, obs, groups, matches, assigned, clubs, orientation, keepers, valid)
    if not seeds:
        return [], []
    direct, supported = track.direct, track.supported
    signs = directions(track)
    samples = None
    results, proofs = [], []
    for seed, k, j, f, u, training in seeds:
        if (any(c.uid == u and c.slot != j and abs(c.tick-seed) <= 42 for c,_,_ in matches)
                or any(c.uid == u and c.slot != j and abs(c.tick-seed) <= 42 for c in assigned)):
            continue
        calibrated = _profile(track, obs, groups, training, seed, direct, supported)
        if not calibrated:
            continue
        colour, count = calibrated
        if not _distance(obs.markers[seed,k,4:7]-colour) <= 17.:
            continue
        series = _window(track, obs, groups, seed, colour, direct, supported)
        if seed not in series or series[seed][:2] != (j,k) or series[seed][2] == 1-j//11:
            continue
        continuation = _local(track, obs, groups, seed, j, f, u, series, signs, valid)
        if not continuation:
            continue
        if any(c.uid != u and obs.markers[c.tick,body,3] >= .62
               and _distance(obs.markers[c.tick,body,4:7]-colour) <= 26. for c,body,_ in matches):
            continue
        if samples is None:
            t, body = np.nonzero(track.live[:,None] & obs.live[:,None] & (obs.markers[:,:,3] >= .62))
            samples = t, body, obs.markers[t,body,4:7]
        if not _signature(track, obs, groups, samples, colour, j//11, direct, supported):
            continue
        results.extend(continuation)
        proofs.append(dict(uid=u, slot=j, registered_tick=seed, training=count,
                           measured_ticks=sorted(c.tick for c in continuation)))
    return results, proofs
