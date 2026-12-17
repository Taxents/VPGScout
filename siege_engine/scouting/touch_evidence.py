"""Join higher-rate motion to established possession on the original clock.

A source interval cannot create a holder, replace a missing identity, or
decide the destination of a release. The directed motion has to belong
to exactly one edge of one unopposed control. A pivot sharing the same
source samples is part of the proof and never an extra vote.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class Edges:
    arrivals: dict
    releases: dict


def _directed(view, intervals, departure):
    edge = "last" if departure else "first"
    spells = {}
    for spell in view.spells:
        if spell.strength >= 2:
            spells.setdefault(spell.slot, []).append(spell)
    result, rejected = {}, set()
    for interval in intervals:
        leg = interval.departure if departure else interval.approach
        if leg is None:
            continue
        j = interval.slot
        p = leg.exposure // 5
        choices = []
        for s in spells.get(j, ()):
            t = getattr(s, edge)
            if (abs(t-p) > 1 or abs(view.seconds[t]-leg.time) > .21
                    or s.first > interval.last//5 or s.last < interval.first//5
                    or not view.direct[t, j] or not view.direct[t, 22] or view.owner[t] != j):
                continue
            lo, hi = min(t, p), max(t, p)
            if (not view.continuous(lo, hi) or view.no_ground[lo:hi+1].any()
                    or not view.identity.follows(lo, hi, j)
                    or view.intervening(lo, hi, j)):
                continue
            owner = view.owner[lo:hi+1]
            if ((owner >= 0) & (owner != j)).any():
                continue
            feet = view.trace.owner[5*lo:5*hi+5]
            if ((feet >= 0) & (feet != j)).any():
                continue
            choices.append((t, j))
        if len(choices) != 1:
            rejected.update(choices)
            continue
        key = choices[0]
        if key in result:
            rejected.add(key)
        result[key] = interval
    return {k:v for k,v in result.items() if k not in rejected}


def bind(view, intervals):
    if not intervals:
        return Edges({}, {})
    return Edges(_directed(view, intervals, False), _directed(view, intervals, True))


def _norm(delta):
    return np.sqrt(np.sum(delta*delta, axis=-1))


def departure(view, spell, nxt):
    """Estimate the initial velocity before considering any destination.

    Two ordinary field samples still have priority. A directed 30 Hz
    departure can establish intent during a sparse launch, provided it
    does not disagree with an actual observed 6 Hz movement. Its last
    exposure must precede the next touch. Endpoints are assessed later.
    """
    from .departures import separates

    t, j = spell.last, spell.slot
    until = min(t+5, view.n, nxt.first+1 if nxt else view.n)
    early = [u for u in range(t+1, until)
             if view.continuous(t, u) and view.direct[u, 22]]
    motion = None
    if early:
        k = early[min(len(early)-1, 1)]
        vector = view.xy[k, 22]-view.xy[t, 22]
        distance = float(_norm(vector))
        speed = view.speed(distance, t, k)
        if distance >= 1.6 and speed >= 5.2 and separates(view, t, k, j):
            motion = k, vector/distance, speed
    hit = view.edges.releases.get((t, j))
    launch = view.launches.get((t, j))
    if hit is None and launch is None:
        return motion
    leg = launch if launch and launch.depth else hit.departure if hit else launch
    stop = leg.references[-1][0]
    last = stop//5
    if ((nxt and stop >= 5*nxt.first+2) or last <= t
            or not view.continuous(t, last) or view.intervening(t, last, j)):
        return motion
    velocity = np.asarray(leg.velocity)
    speed = float(_norm(velocity))
    for k in early:
        delta = view.xy[k, 22]-view.xy[t, 22]
        length = float(_norm(delta))
        if length >= 1.25 and delta@velocity < .55*length*speed:
            return
        if (k >= last and k <= last+1 and view.direct[k, j]
                and _norm(view.xy[k, j]-view.xy[k, 22]) <= 1.45):
            return
    if motion is not None:
        return motion
    if not 8. <= speed <= 43. or leg.separation < 1.65:
        return
    return last, velocity/speed, speed


def _rays(optical, stamps, target, tolerance):
    """Unique camera measurements, selected using an independent neighbourhood."""
    row = np.arange(len(stamps))
    rays = optical.floor[stamps]
    cost = np.where(optical.quality[stamps] >= .58, _norm(rays-target[:, None]), np.inf)
    j = cost.argmin(1)
    point = rays[row, j]
    d = cost[row, j]
    rival = np.where(_norm(rays-point[:, None]) > .60, cost, np.inf).min(1)
    good = (d <= tolerance) & (rival > d+.55)
    return good, point, j


def carry(view, a, b, j):
    """Recheck a short return with a measured ball on both sides of each gap.

    The fitted track constrains the region to inspect. Every missing core
    must have its own unambiguous original camera observation and two
    separate flanks. Neither prediction nor a held shirt label counts.
    """
    optical = view.optical
    if (optical is None or not 1 < b-a <= 6 or not view.continuous(a, b)
            or not view.identity.follows(a, b, j) or view.no_ground[a:b+1].any()
            or not view.known[a:b+1, 22].all() or not view.direct[a:b+1, j].all()
            or not optical.radar_ok[a:b+1].all() or view.intervening(a, b, j)):
        return
    ticks = np.arange(a, b+1)
    hidden = ~view.direct[ticks, 22]
    if (hidden[0] or hidden[-1] or not hidden.any() or hidden.sum() > 2
            or np.any((view.owner[ticks] >= 0) & (view.owner[ticks] != j))):
        return
    actual = 5*ticks+2
    if optical.group[actual[0]] != optical.group[actual[-1]]:
        return
    centre = view.xy[ticks, 22].copy()
    if (_norm(centre-view.xy[ticks, j]) > 2.8).any():
        return
    stamps = np.arange(actual[0], actual[-1]+1)
    t = optical.times[stamps]
    basis = view.seconds[ticks]
    if (not np.isfinite(t).all() or (np.diff(t) <= .012).any()
            or (np.diff(t) > .06).any() or t[-1]-t[0] > 1.06):
        return
    target = np.column_stack([np.interp(t, basis, axis) for axis in centre.T])
    good, point, ray = _rays(optical, stamps, target, .93)
    cores = np.arange(0, len(stamps), 5)
    missing = cores[hidden]
    if (not good[cores].all() or good.mean() < .78 or np.any(~good[:-1] & ~good[1:])
            or not good[missing[:, None]+np.array([-1, 0, 1])].all()):
        return
    if view.trace is not None:
        for foot in (view.trace.owner, view.trace.measured):
            if foot is not None and np.any((foot[stamps] >= 0) & (foot[stamps] != j)):
                return
        if view.trace.contested is not None and view.trace.contested[stamps].any():
            return
    # Compare every sampled approach to every other physical player.
    # A missing rival at a key instant also vetoes the carry.
    others = np.delete(np.arange(22), j)
    rival = _norm(view.xy[ticks[:, None], others]-point[cores, None])
    near = _norm(view.xy[ticks, j]-point[cores])
    present = view.physical[ticks[:, None], others]
    if ((near > 2.45).any() or (present.sum(1) < 18).any()
            or (present & (rival < np.maximum(near+.75, 2.3)[:, None])).any()
            or ((~present).any(0) & (present & (rival < 4.)).any(0)).any()):
        return
    boot = np.column_stack([np.interp(t, basis, axis) for axis in view.xy[ticks, j].T])
    close = point[good]-boot[good]
    dt = np.diff(t[good])
    if ((_norm(close) > 2.55).any() or (_norm(np.diff(close, axis=0)) > 8.*dt+.48).any()
            or (_norm(np.diff(point[good], axis=0)) > 12.*dt+.42).any()):
        return
    return dict(clock="source_grid", references=list(zip(map(int, stamps[good]),
                                                           map(int, ray[good]), strict=True)))
