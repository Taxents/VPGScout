"""Fixture-scoped corroboration from actual adjacent overhead exposures.

The ordinary side and controller proofs are complete before this step. Extra
observations never extend a footprint, name a keeper or earn direct credit.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from siege_engine.vision.observations import status_rows
from .attribution import Cue
from .side_evidence import _raw_side


def _confirmed_panels(track, obs):
    """Only consistent, repeated number/ID matches in separate time windows.

    Left and right switch at halftime. They are panel positions, never team IDs.
    A companion panel is evidence that the shirt spelling was shown by the
    game, with no inference about the ball or whose input caused an action.
    """
    votes = defaultdict(lambda: defaultdict(dict))
    excluded = set()
    rows = status_rows(obs.meta.get("status", []), len(track.pts))
    valid = track.live & obs.live & ~track.blocked & (obs.pts[2::5] == track.pts)
    for row in rows:
        t, uid = row["tick"], row["uid"]
        if not valid[t] or row["q"] < .80:
            continue
        seen = votes[uid][row["number"]]
        if t in seen:
            excluded.add(uid)
        seen[t] = row["side"]
    results = {}
    for uid, numbers in votes.items():
        if uid in excluded or len(numbers) != 1:
            continue
        times = next(iter(numbers.values()))
        if len(times) >= 3 and max(times) - min(times) >= 180:
            results[uid] = times
    return results


def _same_window(rows, sensor):
    keys = [t for t in rows if t in sensor]
    return len(keys) >= 2 and len({sensor[t] for t in keys}) == 1


def recover(track, obs, groups, ordinary, additional, assigned, clubs, orientation, keepers):
    """Read fresh labels only in previously unnamed, independently measured fragments."""
    if orientation not in (0, 1) or not ordinary or not additional:
        return [], {}
    if (len(obs.live) != len(track.pts)
            or any(track.meta.get(k) != obs.meta.get(k) for k in ("match_id", "timebase"))
            or any(k in obs.meta and track.meta.get(k) != obs.meta[k] for k in ("vod", "start_us"))):
        return [], {}
    primary = {int(groups[c.tick, c.slot]) for c in assigned}
    rows = ordinary + additional
    ticks = np.array([c.tick for c, _, _ in rows])
    bodies = np.array([k for _, k, _ in rows])
    sides = _raw_side(track, obs, ticks, bodies, calibration=False)
    confirmed = _confirmed_panels(track, obs)
    people = defaultdict(set)
    places = defaultdict(set)
    by_fragment = defaultdict(dict)
    eligible = track.live & ~track.blocked & obs.live
    for i, (cue, k, row) in enumerate(rows):
        t, slot, uid = cue.tick, cue.slot, cue.uid
        fragment = int(groups[t, slot])
        people[fragment].add(uid)
        places[t, uid].add(slot)
        if (fragment < 0 or fragment in primary or uid in keepers or cue.kind not in ("handle", "shirt")
                or (clubs[uid] ^ orientation) != slot // 11 or row.get("votes", 0) < 2
                or t % 2 != int(bool(row.get("paired"))) or track.pts[t] != obs.pts[t * 5 + 2]
                or obs.bodies[t, k, 3] < .64 or track.camera[t, 3] > 1.3
                or not eligible[t] or sides[i] != slot // 11):
            continue
        by_fragment[fragment][t] = cue, row
    accepted = {}
    for fragment, readings in by_fragment.items():
        if len(people[fragment]) != 1:
            continue
        for t, (first, _) in readings.items():
            n = 2 if first.kind == "handle" else 3
            times = range(t, t + n)
            uid, slot = first.uid, first.slot
            if any(s not in readings or places[s, uid] != {slot}
                   or readings[s][0].kind != first.kind for s in times):
                continue
            if any(track.pts[s] <= track.pts[s - 1] or obs.cut[s]
                   or abs(readings[s][1]["x"] - readings[s - 1][1]["x"]) > 23
                   or abs(readings[s][1]["y"] - readings[s - 1][1]["y"]) > 22
                   for s in range(t + 1, t + n)):
                continue
            if first.kind == "shirt" and not _same_window(times, confirmed.get(uid, {})):
                continue
            kind = "paired_handle" if first.kind == "handle" else "panel_shirt"
            for s in times:
                cue, _ = readings[s]
                accepted[s, slot] = Cue(slot, uid, s, kind, min(cue.strength, .82), False)
    return list(accepted.values()), dict(neighbours=len(additional), bodies=len(by_fragment),
                                         panel_accounts=len(confirmed), supported=len(accepted))
