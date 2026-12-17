"""Opt-in, post-classification proof for an otherwise anonymous keeper pass.

A colour is useful only on this fixture, for the one registered keeper on an
already known side. The release classifier, its outcome and every earlier
identity decision are frozen before this module runs. Four adjacent, real
camera feet must each agree independently with the HUD, a distinctive local
kit and an isolated moving goal-area occupant. Nothing propagates beyond
these four exposures.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from siege_engine.tracking.ball import ground
from siege_engine.tracking.pitch import radar_xy
from siege_engine.tracking.registration import trusted_radar
from siege_engine.tracking.timeline import CAMERA, CAMERA_OK
from .attribution import Credit, keeper_cues
from .keeper_clock import landmarks as _phase
from .side_evidence import _colours, _raw_side


REVISION = "keeper-distribution-1"
WIDTH = 4


@dataclass(frozen=True)
class Window:
    uid: int
    slot: int
    start: int
    end: int
    bodies: tuple
    hud: tuple
    training: tuple
    outfield: tuple
    lab: tuple
    margin: float
    error: float
    landmarks: tuple = ()


@dataclass(frozen=True)
class Distribution(Credit):
    window: Window | None = None

    def proof(self):
        raw = super().proof()
        source = self.window
        if source is None:
            raise ValueError("Missing keeper exposure proof")
        raw["distribution"] = dict(
            method=REVISION, camera_indices=source.bodies, hud_indices=source.hud,
            hud_clock=source.landmarks, calibration_samples=source.training[0],
            calibration_windows=source.training[1], outfield_samples=source.outfield,
            kit_lab=source.lab, minimum_margin=source.margin, worst_error=source.error)
        return raw


def _norm(x):
    return np.sqrt(np.sum(np.square(x), axis=-1))


def _targets(track, obs, identity):
    """Deepest isolated player on a known side, reobserved on every exposure."""
    n = len(track.pts)
    if (obs is None or obs.meta.get("clock") != "presentation"
            or obs.meta.get("match_id") != track.meta["match_id"]
            or len(obs.pts) != 5*n or len(obs.live) != n
            or list(obs.meta.get("timebase", ())) != list(track.meta["timebase"])
            or obs.meta.get("origin_pts") != track.meta.get("origin_pts")
            or str(obs.meta.get("vod", "")) != str(track.meta.get("vod", ""))):
        return
    pose = track.pose()
    alive = (obs.live & ~obs.cut & track.live & ~track.blocked & ~track.boundaries
             & ((track.flags & CAMERA_OK) != 0) & (obs.pts[2::5] == track.pts)
             & (track.pts != np.iinfo(np.int64).min)
             & np.isfinite(pose).all(1) & (pose[:, 3] <= 1.1))
    use = track.identity_supported[:, :22]
    visible = track.direct[:, :22] & (identity.index >= 0)
    sign = identity.direction[:, None]*(1-2*(np.arange(22)//11))
    x = track.xy[:, :22, 0]
    axis = np.where(sign > 0, x, 105.-x)
    y = track.xy[:, :22, 1]-34.
    distance = np.hypot(axis, y)
    distance[~use] = np.inf
    rank = distance.reshape(n, 2, 11)
    first, second = np.partition(rank, 1, axis=2)[:, :, :2].transpose(2, 0, 1)
    # Keep every ordinary competitor, including a disputed return. Require
    # all eleven in support and every own goal-area player directly measured.
    quorum = use.reshape(n, 2, 11).all(2) & (visible.reshape(n, 2, 11).sum(2) >= 6)
    quorum &= ~((~visible & (distance < 24.)).reshape(n, 2, 11).any(2))
    enough = (first < 13.) & (second > first+5.5) & quorum & alive[:, None]
    candidate = np.repeat(enough, 11, axis=1) & (distance == np.repeat(first, 11, axis=1))
    candidate &= (visible & (sign != 0) & (axis >= 0.) & (abs(y) <= 9.16)
                  & (track.source[:, :22] == CAMERA))
    t, j = np.nonzero(candidate)
    if len(t) < WIDTH:
        return

    bodies = obs.bodies[t]
    p = ground(bodies[:, :, :2], pose[t, None])
    cost = _norm(p-track.xy[t, j, None])
    cost[(bodies[:, :, 3] < .39) | (bodies[:, :, 2] < 15.) | ~np.isfinite(cost)] = np.inf
    i = np.arange(len(t))
    k = cost.argmin(1)
    a, b = np.partition(cost, 1, axis=1)[:, :2].T
    pos = p[i, k]
    rival = _norm(track.xy[t, :22]-pos[:, None])
    rival[~use[t]] = np.inf
    rival[i, j] = np.inf
    good = (a < .08) & (b >= 2.4) & (rival.min(1) > 3.) & (bodies[i, k, 3] >= .55)
    for hint in (-1, 1):
        adjacent = (t+hint).clip(0, n-1)
        same = ~track.boundaries[np.maximum(t, adjacent)]
        lost = ~use[t] & use[adjacent]
        delta = _norm(track.xy[adjacent, :22]-pos[:, None])
        good &= ~(same & (lost & (delta < 4.)).any(1))
    t, j, k = t[good], j[good], k[good]
    if not len(t):
        return

    good = _raw_side(track, obs, t, k, calibration=True) == j//11
    r = trusted_radar(track, obs.radar)[t]
    world = radar_xy(track, r, ticks=t)
    sides = j//11
    rows = np.arange(len(t))
    distinct = (r[rows, :, sides+2] >= 165) & (r[rows, :, 3-sides] <= 80)
    target = np.column_stack([np.where(sign[t, j] > 0, 0., 105.), np.full(len(t), 34.)])
    zone = _norm(world-target[:, None])
    deep = distinct & (zone < distance[t, j, None]+5.5)
    good &= deep.sum(1) == 1
    t, j, k, h = t[good], j[good], k[good], deep[good].argmax(1)
    if not len(t):
        return
    colours = _colours(obs, t, k)
    quality = obs.bodies[t, k, 3]
    scale = obs.bodies[t, k, 2]
    box = np.zeros((n, 22), bool)
    for c in keeper_cues(track, identity.direction, identity.roster):
        box[c.tick, c.slot] = True
    seeds = box[t, j] & (axis[t, j] <= 7.5) & (quality >= .72)
    return t, j, k, h, colours, quality, scale, seeds, alive


def _field(track, obs, eligible):
    """Separate negative controls for each side, well outside both boxes."""
    tests = np.flatnonzero(eligible)[::5]
    i, k = np.nonzero((obs.bodies[tests, :, 3] >= .80) & (obs.bodies[tests, :, 2] >= 15.))
    t = tests[i]
    if not len(t):
        return
    p = ground(obs.bodies[t, k, :2], track.pose(t))
    centre = (p[:, 0] > 24) & (p[:, 0] < 81) & (p[:, 1] > 0) & (p[:, 1] < 68)
    t, k = t[centre], k[centre]
    if not len(t):
        return
    side = _raw_side(track, obs, t, k, calibration=True)
    keep = side >= 0
    if not keep.any():
        return
    return t[keep], side[keep], _colours(obs, t[keep], k[keep])


def _palette(t, colours):
    """Even and odd half-minute blocks must independently predict each other."""
    if len(colours) < 50 or len(np.unique(t//180)) < 5:
        return
    even = t//180 % 2 == 0
    if min(even.sum(), (~even).sum()) < 15:
        return
    one = np.median(colours[even], axis=0)
    two = np.median(colours[~even], axis=0)
    if _norm(one-two) > 12:
        return
    errors = np.where(even, _norm(colours-two), _norm(colours-one))
    # A flat repeated swatch is not a set of independently measured shirts.
    if (not 3 <= np.median(errors) <= 14 or np.quantile(errors, .75) > 22
            or min(np.mean(errors[even] < 21.), np.mean(errors[~even] < 21.)) < .70):
        return
    return np.median(colours, axis=0)


def _outfield(t, colours, keeper):
    """Check a patterned field shirt's full distribution for colour overlap."""
    if len(colours) < 250 or len(np.unique(t//180)) < 10:
        return
    even = t//180 % 2 == 0
    if min(even.sum(), (~even).sum()) < 90:
        return
    if _norm(np.median(colours[even], 0)-np.median(colours[~even], 0)) > 12.:
        return
    gap = _norm(colours-keeper)
    if np.mean(gap < 18.) > .0025 or np.quantile(gap, .02) < 24.:
        return
    return np.median(colours, axis=0)


def _learn(samples, contrast, fragments, side, block, fragment):
    t, j, _, _, colours, _, _, training, _ = samples
    ft, fs, fc = contrast
    # Hold out the entire candidate tracklet and the surrounding time block
    # plus a ten-second guard on either side, including a straddling window.
    lo, hi = 180*block-60, 180*block+240+WIDTH
    keep = ((t < lo) | (t >= hi)) & (fragments != fragment) & training & (j//11 == side)
    centre = _palette(t[keep], colours[keep])
    if centre is None:
        return
    field = []
    sizes = []
    for s in (0, 1):
        pick = ((ft < lo) | (ft >= hi)) & (fs == s)
        model = _outfield(ft[pick], fc[pick], centre)
        if model is None or _norm(model-centre) < 38.:
            return
        field.append(model)
        sizes.append(int(pick.sum()))
    count = int(keep.sum()), len(np.unique(t[keep]//180))
    return centre, np.asarray(field), count, tuple(sizes)


def windows(track, obs, identity, *, wanted=None):
    """Measure an anonymous keeper role before examining any name or outcome.

    The optional wanted set only limits work to (release tick, slot) pairs.
    It has no effect on the training data or decision bounds of any window.
    """
    track = track.analysis_view()
    roster = identity.roster
    keepers = {s: [u for u, row in roster.items() if row["role"] == "GK" and row["side"] == s]
               for s in (0, 1)}
    if any(len(keepers[s]) != 1 or sum(p["side"] == s for p in roster.values()) != 11 for s in (0, 1)):
        return []
    samples = _targets(track, obs, identity)
    if samples is None:
        return []
    t, j, k, h, colours, quality, scale, _, eligible = samples
    contrast = _field(track, obs, eligible)
    if contrast is None:
        return []
    cache = {}
    rows = []
    fragments = identity.index[t, j]
    seconds = track.time
    for side in (0, 1):
        uid = keepers[side][0]
        if roster[uid].get("withheld"):
            continue
        indices = np.flatnonzero(j//11 == side)
        if not len(indices):
            continue
        cuts = (np.diff(t[indices]) != 1) | (np.diff(fragments[indices]) != 0)
        for group in np.split(indices, np.flatnonzero(cuts)+1):
            for offset in range(len(group)-WIDTH+1):
                w = group[offset:offset+WIDTH]
                a = int(t[w[0]])
                b, slot = a+WIDTH, int(j[w[0]])
                if wanted is not None and not any((p, slot) in wanted for p in range(a, b)):
                    continue
                pos = track.xy[a:b, slot]
                dt = np.diff(seconds[a:b])
                if (not .08 <= dt.min() <= dt.max() <= .245
                        or _norm(pos[-1]-pos[0]) < .45
                        or np.max(_norm(np.diff(pos, axis=0))/dt) > 10.5
                        or np.max(scale[w]) > 1.45*np.min(scale[w])
                        or min(quality[w[0]], quality[w[-1]]) < .64 or np.max(quality[w]) < .75):
                    continue
                key = side, a//180, int(fragments[w[0]])
                if key not in cache:
                    cache[key] = _learn(samples, contrast, fragments, *key)
                if cache[key] is None:
                    continue
                centre, other, count, neg = cache[key]
                error = _norm(colours[w]-centre)
                rivals = _norm(colours[w, None]-other)
                margin = rivals.min(1)-error
                if error.max() > 18. or margin.min() < 22. or np.min(rivals) < 34.:
                    continue
                rows.append(Window(uid, slot, a, b, tuple(map(int, k[w])), tuple(map(int, h[w])),
                                   count, neg, tuple(round(float(c), 1) for c in centre),
                                   round(float(margin.min()), 1), round(float(error.max()), 1)))
    clock = _phase(track, obs, identity.index, [p for h in rows for p in range(h.start, h.end)])
    return [replace(h, landmarks=tuple(clock[p] for p in range(h.start, h.end))) for h in rows
            if all(p in clock for p in range(h.start, h.end))]


def _vacant(track, identity, raw, window):
    """Any competing assignment or real name overrides an anonymous role."""
    a, b, j, uid = window.start, window.end, window.slot, window.uid
    f = identity.index[a, j]
    if f < 0 or identity.index[b-1, j] != f:
        return False
    if any((tick, j) in identity.credits for tick in range(a, b)):
        return False
    if any(c.uid == uid and a <= tick < b for (tick, _), c in identity.credits.items()):
        return False
    for hit in raw:
        t = hit["tick"]
        if not 0 <= t < len(track.pts) or t < a-36 or t >= b+36:
            continue
        if a <= t < b and hit.get("conflict"):
            return False
        # Reserve even a sparse local reading of this account for the
        # dedicated label path. A colour vote cannot complete an OCR pair.
        if identity.index[t, j] == f and hit["uid"] == uid:
            return False
    return True


def _competing(identity, matches, w):
    f = identity.index[w.start, w.slot]
    for cue, _, _ in matches:
        t = cue.tick
        if cue.slot == w.slot and identity.index[t, w.slot] == f and cue.uid != w.uid:
            return True
        if w.start-36 <= t < w.end+36 and cue.uid == w.uid and cue.slot != w.slot:
            return True
    return False


def _possible(track, identity, events):
    live = track.direct
    blocked = track.contact_blocked
    wanted = {}
    for e in events:
        t, j = e.start, e.slot
        if (e.kind != "pass" or "actor" in e.credits or e.data.get("intent") != "pass"
                or e.data.get("actor_withheld") or e.data.get("actor_conflict")
                or j is None or not 0 <= j < 22 or not 0 <= t < len(track.pts)
                or identity.index[t, j] < 0 or identity.at(t, j, measured=False) is not None
                or blocked[t] or not live[t, 22] or track.source[t, j] != CAMERA):
            continue
        sign = identity.direction[t]*(1-2*(j//11))
        body = track.xy[t, j]
        x = body[0] if sign > 0 else 105.-body[0]
        if (not sign or x < 0 or np.hypot(x, body[1]-34.) >= 13.
                or _norm(body-track.xy[t, 22]) > 1.7):
            continue
        key = t, j
        # Exactly one classified release may occupy this physical instant.
        wanted[key] = None if key in wanted else e
    return {key: event for key, event in wanted.items() if event is not None}


def attach(track, obs, identity, events):
    """Attach secondary proof only after classification and all outcome tests."""
    from collections import Counter
    from .recognition import _measured

    result = dict(method=REVISION, checked=0, supported=0, credits=0, ticks=0)
    if obs is None or not identity.roster:
        return result
    track = track.analysis_view()
    wanted = _possible(track, identity, events)
    result["checked"] = len(wanted)
    if not wanted:
        return result
    candidates = windows(track, obs, identity, wanted=wanted)
    result["supported"] = len(candidates)
    if not candidates:
        return result
    matches = list(_measured(track, obs, identity.roster, identity.index, Counter()))
    if any(hit.get("paired") for hit in obs.reads):
        matches.extend(_measured(track, obs, identity.roster, identity.index, Counter(), paired=True))
    for (t, j), event in sorted(wanted.items()):
        choices = [w for w in candidates if w.slot == j and w.start <= t < w.end
                   and _vacant(track, identity, obs.reads, w) and not _competing(identity, matches, w)]
        if len({w.uid for w in choices}) != 1:
            continue
        w = min(choices, key=lambda x: (abs(x.start+x.end-1-2*t), x.error, -x.margin, x.start))
        if (identity.roster[w.uid].get("withheld")
                or any(c.uid == w.uid for c in event.credits.values())):
            continue
        fragment = np.flatnonzero(identity.index[:, j] == identity.index[t, j])
        first, last = int(fragment[0]), int(fragment[-1])+1
        credit = Distribution(w.uid, j, 2, .72, t, "keeper_kit", first, last, WIDTH,
                              w.start, w.end, w)
        event.credit("actor", credit)
        for p in range(w.start, w.end):
            identity.credits[p, j] = replace(credit, tick=p)
        identity.by_uid[w.uid] += WIDTH
        result["credits"] += 1
        result["ticks"] += WIDTH
    return result
