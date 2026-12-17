"""An independently observed set-up after an abrupt formation change.

A camera pan can leave a goal kick off-screen while the HUD still shows
the stationary ball. Require an actual repeated placement, an approach
and subsequent travel. No markers are borrowed from the other side of a
dissolve, no coordinates are generated from field dimensions and no player
is identified as the kicker.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ball import BALL_BIT, N_IMAGE, ground, in_bounds, lift
from .ball_motion import _distance
from .ball_segments import _ordered
from .ball_setups import _contrary
from .goal_changes import _placements
from .registration import trusted_radar
from .smoother import commit
from .timeline import AIR, CAMERA_OK, CUT, DIRECT, ORIGIN, RESTART, SCALE, STOP


@dataclass(slots=True)
class Placement:
    start: int
    end: int
    release: int
    centre: np.ndarray
    measured: np.ndarray
    points: np.ndarray
    approach: str
    departure: str
    camera: int


def _approach(track, obs, rows, centre):
    """The same grounded body waits back and then approaches the placement."""
    visible = ((track.flags[rows] & CAMERA_OK) != 0) & (track.camera[rows, 3] < 1.65)
    bodies = obs.bodies[rows]
    feet = ground(bodies[:, :, :2], track.pose(rows)[:, None])
    ok = visible[:, None] & (bodies[:, :, 3] >= .46) & (bodies[:, :, 2] >= 13.)
    gap = np.where(ok, _distance(feet-centre), np.inf)
    nearest = np.arange(len(rows)), gap.argmin(1)
    foot = gap[nearest]
    camera = feet[nearest]
    player = track.xy[rows, :22]
    direct = np.isin(track.source[rows, :22], DIRECT)
    direct &= (track.disputes[rows, None] & (1 << np.arange(22, dtype=np.uint32))) == 0
    dist = np.where(direct, _distance(player-centre), np.inf)
    # Rows run until three centres after the last location at rest. The
    # run-up can begin well before the ball is visible under the kicker.
    stop = len(rows)-4
    sign = 1 if centre[0] < 52.5 else -1
    for how, paths, xy in (("body", foot[:, None], camera[:, None]), ("track", dist, player)):
        for end in range(max(stop-3, 5), len(rows)):
            here = np.flatnonzero(paths[end] < 1.85)
            for column in here:
                d = paths[:end+1, column]
                gap = np.arange(max(0, end-10), end)
                delta = xy[gap, column]-centre
                waiting = ((d[gap] > 2.85) & (d[gap] <= 7.1)
                           & (sign*delta[:, 0] < -1.65) & (abs(delta[:, 1]) < 3.65))
                if waiting.sum() < 3:
                    continue
                a = gap[waiting][-3]
                at = np.flatnonzero(np.isfinite(d[a:]))+a
                if (len(at) < 4 or np.diff(at).max() > 3
                        or np.sum((d[at] >= 1.7) & (d[at] < 3.75)) < 1):
                    continue
                change = np.diff(d[at])
                step = _distance(np.diff(xy[at, column], axis=0))
                if ((step < 2.65*np.diff(at)).all() and (change <= .95).all()
                        and (change >= -2.35*np.diff(at)).all()
                        and d[a]-d[end] >= 1.5):
                    return how


def _advance(p, sign, clock, centre):
    """Measured outward progress without assuming whether the ball is high."""
    dt = np.diff(clock)
    dx = np.diff(p, axis=1)
    lengths = _distance(dx)
    velocity = dx/dt[None, :, None]
    first = p[:, 0]-centre
    turn = _distance(np.diff(velocity, axis=1))[:, 0]
    return (((lengths > .65).all(1)) & (lengths < .55+40.*dt).all(1)
            & (turn <= 14.8)
            & ((dx[:, 0]*dx[:, 1]).sum(1) > .71*lengths[:, 0]*lengths[:, 1])
            & (sign*(p[:, -1, 0]-centre[0]) > .75)
            & (_distance(p[:, -1]-centre) > 3.4)
            & ((first*dx[:, 0]).sum(1) > .38*_distance(first)*lengths[:, 0]))


def _departure(track, obs, c, last, centre):
    """Three measured moving points, permitted to miss one exposure."""
    sign = 1 if centre[0] < 52.5 else -1
    seconds = track.time
    # The flight may already have left the screen. A lateral camera sweep
    # alone is never used for position, height, velocity or direction.
    for offset in range(1, 4):
        for spacing in ((0, 1, 2), (0, 1, 3), (0, 2, 3)):
            rows = last+offset+np.asarray(spacing)
            if rows[-1] >= len(seconds) or c.group[rows[-1]] != c.group[last]:
                continue
            elapsed = seconds[rows[0]]-seconds[last]
            rel = np.diff(seconds[last:rows[-1]+1])
            valid = obs.pts[5*rows+2] == track.pts[rows]
            if ((rel < .09).any() or (rel > .25).any() or not valid.all()
                    or not obs.live[rows].all() or track.blocked[rows].any()):
                continue
            q = c.quality[rows, N_IMAGE:]
            allowed = (q >= .72) & (c.conflict[rows] < .43)
            d = _distance(c.xy[rows[0], N_IMAGE:]-centre)
            allowed[0] &= (d > .9) & (d < .5+40.*elapsed)
            slots = np.column_stack(np.nonzero(allowed[0, :, None, None] &
                                               allowed[1, None, :, None] &
                                               allowed[2, None, None, :]))
            if not len(slots):
                continue
            p = c.xy[rows, N_IMAGE+slots]
            strong = np.mean(q[np.arange(3), slots], axis=1) > .82
            velocity = (p[:, 2]-p[:, 0])/(seconds[rows[2]]-seconds[rows[0]])
            prediction = p[:, 0]-velocity*elapsed
            okay = (_advance(p, sign, seconds[rows], centre) & strong
                    & (_distance(prediction-centre) < 1.85+1.*offset))
            if okay.any():
                return int(rows[-1]), "hud"


def _continued(track, obs, c, rows, selected, marker, earlier_height, centre):
    """Where the overlay hides phases, require a second actual paired height.

    Use a five-centre moving trace bracketed by separate HUD points. A
    single isolated glyph at the expected range is not enough.
    """
    next_rows = np.arange(rows[-1]+1, rows[-1]+3)
    at = np.r_[rows, next_rows]
    if (at[-1] >= len(track.pts) or c.group[at[0]] != c.group[at[-1]]
            or not obs.live[at].all() or track.blocked[at].any()
            or not (track.flags[at] & CAMERA_OK).all()
            or (track.camera[at, 3] >= 1.65).any()
            or not np.array_equal(obs.pts[5*at+2], track.pts[at])):
        return False
    clock = track.time[at]
    if (np.diff(clock) < .09).any() or (np.diff(clock) > .25).any():
        return False
    base = c.ray_world[rows, selected]
    v = (base[-1]-base[0])/(clock[2]-clock[0])
    estimate = base[-1]+v*(clock[3:]-clock[2])[:, None]
    ray = c.ray_world[next_rows]
    residual = _distance(ray-estimate[:, None])
    ok = ((c.confidence[next_rows, :N_IMAGE] >= .48) & (c.ray_q[next_rows] > .3)
          & (c.frozen[next_rows] < 4) & (residual < 1.75))
    if not ok.any(1).all():
        return False
    peaks = np.where(ok, residual, np.inf).argmin(1)
    end, j = int(at[-1]), int(peaks[-1])
    if c.confidence[end, j] < .72 or c.ray_q[end, j] < .45:
        return False
    endpoint = c.xy[end, N_IMAGE:]
    h = c.height[end, :, j]
    elapsed = track.time[end]-track.time[rows[0]-1]
    incoming = marker-centre
    delta = endpoint-marker
    paired = ((c.quality[end, N_IMAGE:] >= .65) & (c.conflict[end] < .4)
              & (c.error[end, :, j] < 1.6) & (h > earlier_height+.5)
              & (h < min(13., earlier_height+14.*elapsed))
              & (_distance(delta) < .55+40.*elapsed)
              & ((delta @ incoming) > .82*_distance(delta)*_distance(incoming)))
    return paired.any()


def _optical(track, obs, c, last, centre):
    """A short grounded outlet or the camera following a long clearance.

    The ground projection of a rising ball can diverge from its HUD marker.
    Check an earlier marker against the camera line of sight in that case.
    None of these launch projections become ball locations.
    """
    sign = 1 if centre[0] < 52.5 else -1
    clock = track.time
    for first in range(last+1, min(last+5, len(track.pts)-2)):
        rows = np.arange(first, first+3)
        if c.group[rows[-1]] != c.group[last]:
            break
        if (track.blocked[rows].any() or not (track.flags[rows] & CAMERA_OK).all()
                or not np.array_equal(obs.pts[5*rows+2], track.pts[rows])
                or not obs.live[rows].all() or (track.camera[rows, 3] >= 1.65).any()):
            continue
        gaps = np.diff(clock[last:rows[-1]+1])
        if (gaps < .09).any() or (gaps > .25).any():
            continue
        elapsed = clock[first]-clock[last]
        dt = clock[rows[-1]]-clock[first]
        strength = c.confidence[rows, :N_IMAGE]
        valid = ((strength >= .68) & (c.ray_q[rows] > .40)
                 & (c.frozen[rows] < 4) & in_bounds(c.ray_world[rows]))
        r = _distance(c.ray_world[first]-centre)
        valid[0] &= (r > .9) & (r < 1.+44.*elapsed)
        slots = np.column_stack(np.nonzero(valid[0, :, None, None] &
                                           valid[1, None, :, None] &
                                           valid[2, None, None, :]))
        if not len(slots):
            continue
        p = c.ray_world[rows, slots]
        velocity = (p[:, 2]-p[:, 0])/dt
        site = p[:, 0]-velocity*elapsed
        fit = _advance(p, sign, clock[rows], centre) & (_distance(site-centre) < 3.2)
        for k in np.flatnonzero(fit):
            near = c.xy[rows, N_IMAGE:]-p[k, :, None]
            joint = ((_distance(near) < 1.65) & (c.quality[rows, N_IMAGE:] >= .76)
                     & (c.conflict[rows] < .4)).any(1)
            if joint.sum() >= 2:
                return int(rows[-1]), "paired"
            ordered = _ordered(track, obs, rows, slots[k])
            if ordered and joint.any() and _distance(p[k, 0]-centre) < 6.5:
                return int(rows[-1]), "ground"
            if first <= last+1 or sign*velocity[k, 0] < 11.:
                continue
            prev = first-1
            q = c.quality[prev, N_IMAGE:]
            marker = c.xy[prev, N_IMAGE:]
            projected = p[k, 0] - velocity[k]*(clock[first]-clock[prev])
            height, error = lift(projected, track.pose(first), marker)
            confirm = ((q > .82) & (c.conflict[prev] < .40)
                       & (height >= -.3) & (height < 7.5) & (error < 1.65)
                       & (sign*(marker[:, 0]-centre[0]) > 2.5)
                       & (_distance(marker-centre) < 1.2+40.*(clock[prev]-clock[last])))
            if confirm.any() and ordered:
                return int(rows[-1]), "loft"
            for index in np.flatnonzero(confirm):
                if _continued(track, obs, c, rows, slots[k], marker[index], height[index], centre):
                    return int(rows[-1]+2), "rising"


def _site(track, obs, t, centre):
    """Count distinct stations seen by the camera during the hold."""
    sampled = 5*t[:, None]+np.arange(5)
    poses = track.pose(t)
    pts = obs.pts[sampled]
    numerator, denominator = obs.meta["timebase"]
    valid = (pts != np.iinfo(np.int64).min) & ((track.flags[t, None] & CAMERA_OK) != 0)
    dt = (np.where(valid, pts, 0)-track.pts[t, None])*(numerator/denominator)
    valid &= ((track.camera[t, 3, None] < 1.68) & (abs(dt-np.arange(-2, 3)/30.) < .016))
    bank = obs.ball[sampled]
    ray = ground(bank[..., :2], poses[:, None, None])
    seen = (valid[..., None] & (bank[..., 2] > .50)
            & (_distance(ray-centre) < 1.65))
    near = seen.any(2)
    return int(np.count_nonzero(near[:, 2] | (near.sum(1) >= 2)))


def _clock(track, obs, area):
    time = np.diff(track.time[area])
    if (time < .09).any() or (time > .25).any():
        return False
    pts = obs.pts[5*area[:, None]+np.arange(5)]
    if not np.array_equal(pts[:, 2], track.pts[area]):
        return False
    valid = pts != np.iinfo(np.int64).min
    if (valid[:, 1:] & valid[:, :-1] & (pts[:, 1:] <= pts[:, :-1])).any():
        return False
    num, den = obs.meta["timebase"]
    elapsed = (np.where(valid, pts, 0)-track.pts[area, None])*(num/den)
    # A nearest presentation on a 59.94 Hz source can move by one
    # native frame relative to the centre.
    timed = valid & (abs(elapsed-np.arange(-2, 3)/30.) <= .018)
    return bool(timed[:, :2].any(1).all() and timed[:, 3:].any(1).all())


def _measured_lift(track, obs, c, flight, last, centre):
    """Confirm a launch with three independent optical and HUD pairs."""
    if flight is None:
        return
    rows = np.arange(last+1, min(last+7, len(track.pts)))
    slot, ray = flight.slot[rows], flight.ray[rows]
    rows = rows[(c.group[rows] == c.group[last]) & (slot >= N_IMAGE)
                & (slot < c.xy.shape[1]) & (ray >= 0) & (ray < c.ray_q.shape[1])
                & ~flight.radar_veto[rows]]
    slot, ray = flight.slot[rows], flight.ray[rows]
    ok = ((c.quality[rows, slot] > .78) & (c.ray_q[rows, ray] > .46)
          & (c.error[rows, slot-N_IMAGE, ray] < 1.4)
          & (abs(flight.z[rows]-c.height[rows, slot-N_IMAGE, ray]) < .02)
          & (_distance(flight.xy[rows]-c.xy[rows, slot]) < .01))
    rows = rows[ok][:3]
    if (len(rows) != 3 or rows[0] > last+3 or np.diff(rows).max() > 2
            or not _clock(track, obs, np.arange(last, rows[-1]+1))):
        return
    seconds = track.time[rows]
    elapsed = seconds[0]-track.time[last]
    p, h = flight.xy[rows], flight.z[rows]
    vertical = np.diff(h)/np.diff(seconds)
    direction = (p[-1]-p[0])/(seconds[-1]-seconds[0])
    sign = 1. if centre[0] < 52.5 else -1.
    if (h[0] > .75 and h[-1] < 13. and vertical.min() > .5 and vertical.max() < 14.
            and _advance(p[None], sign, seconds, centre)[0]
            and _distance(p[0]-direction*elapsed-centre) < 1.65
            and abs(h[0]-vertical[0]*elapsed) < 1.3):
        return int(rows[-1]), "lift"


def _waiting(track, obs, first, last, centre):
    """A visible waiting body and a nearby measured foot, never an identity."""
    rows = np.arange(max(first, last-15), last+3)
    body = obs.bodies[rows]
    delta = ground(body[:, :, :2], track.pose(rows)[:, None])-centre
    sign = 1. if centre[0] < 52.5 else -1.
    waiting = (((track.flags[rows, None] & CAMERA_OK) != 0)
               & (track.camera[rows, 3, None] < 1.65) & (body[:, :, 3] > .50)
               & (body[:, :, 2] >= 13.) & (sign*delta[:, :, 0] < -2.35)
               & (_distance(delta) < 6.7) & (abs(delta[:, :, 1]) < 2.8))
    hit = (np.isin(track.source[rows, :22], DIRECT)
           & (_distance(track.xy[rows, :22]-centre) < 1.5))
    return waiting[:-5].any(1).sum() >= 3 and hit[-4:].any()


def find(track, obs, c, flight=None):
    resets = track.meta.get("formation_resets", ())
    if (not resets or obs.meta.get("clock") != "presentation"
            or obs.meta.get("match_id") != track.meta.get("match_id")
            or tuple(obs.meta["timebase"]) != tuple(track.meta["timebase"])):
        return
    hud = trusted_radar(track, obs.radar)
    clean = track.live & obs.live
    for mixed, _, clear in resets:
        clean[max(0, mixed):clear] = False
    for held, centre in _placements(hud, clean, c.group):
        matching = [(pivot, clear) for mixed, pivot, clear in resets
                    if 0 <= mixed <= pivot <= clear <= held[0] <= pivot+6
                    and track.flags[pivot] & CUT and c.group[pivot] == c.group[held[0]]]
        if len(matching) != 1 or not in_bounds(centre):
            continue
        ticks = held
        if len(ticks) < 9:
            continue
        # A nearby player can push the true, repeated footprint below
        # the four globally ranked peaks at the start of the approach.
        q = hud[ticks, :, 4].astype(np.float32)/255
        points = (hud[ticks, :, :2]-ORIGIN)*SCALE
        distance = _distance(points-centre)
        eligible = ((q >= .80) & (distance < 1.35) & in_bounds(points)
                    & (hud[ticks, :, 2:4].max(2) < 108))
        loc = np.where(eligible, q-.18*distance, -1.).argmax(1)
        use = np.flatnonzero(eligible.any(1))
        if (len(use) < 9 or np.diff(ticks[use]).max() > 7
                or np.median(q[use, loc[use]]) < .91):
            continue
        rows = ticks[use]
        first, last = int(rows[0]), int(rows[-1])
        area = np.arange(first, last+1)
        if (last+3 >= len(track.pts) or first-matching[0][1] > 6 or len(area) > 100
                or c.group[last+3] != c.group[first] or track.blocked[first:last+4].any()
                or len(rows) < .57*len(area) or not clean[first:last+4].all()
                or _contrary(c, area, centre)):
            continue
        if not _clock(track, obs, np.arange(first, last+4)):
            continue
        count = _site(track, obs, area, centre)
        if count < 4:
            continue
        approach = _approach(track, obs, np.arange(first, last+4), centre)
        lift = _measured_lift(track, obs, c, flight, last, centre)
        if approach is None:
            # Do not rely on an apparent player handover. The ball itself
            # has to leave this site on a verified three-pair flight.
            if lift is None or not _waiting(track, obs, first, last, centre):
                continue
            approach = "waiting"
        depart = (lift or _departure(track, obs, c, last, centre)
                  or _optical(track, obs, c, last, centre))
        if depart is None:
            continue
        end, method = depart
        if (not clean[last:end+1].all() or not _clock(track, obs, np.arange(last, end+1))
                or any(a <= end and b > first for a, b in track.meta.get("misregistered_hud", ()))):
            continue
        yield Placement(first, last, end, centre, rows, points[use, loc[use]], approach, method, count)


def constrain(track, obs, c, flight, scores):
    """Quarantine weak excursions which cannot leave and return to a true hold."""
    accepted = []
    for hold in find(track, obs, c, flight):
        area = np.arange(hold.start, hold.end+1)
        if (track.supported[area, 22].any() or (flight.slot[area] >= 0).any()
                or (track.flags[area] & AIR).any() or flight.depth_gap[area].any()
                or flight.radar_veto[area].any()):
            continue
        observed = hold.measured
        i = np.searchsorted(observed, area)
        before = observed[np.maximum(0, i-1)]
        after = observed[i]
        seconds = track.time
        elapsed = np.minimum(seconds[area]-seconds[before], seconds[after]-seconds[area])
        # Do not let a moving icon draw a long detour between two actual
        # readings at rest. Existing high-confidence options are untouched.
        delta = _distance(c.xy[area]-hold.centre)
        far = delta > np.maximum(5., 1.5+37.*elapsed[:, None])
        q = scores[area, :c.xy.shape[1]]
        suppress = (q >= .44) & (q < .72) & far
        scores[area, :c.xy.shape[1]] = np.where(suppress, 0., q)
        accepted.append(hold)
    return accepted


def recover(track, holds, *, method=13):
    """Use only the original measured HUD rows, with no transfer of credit."""
    supported = track.supported[:, 22]
    for hold in holds:
        area = np.arange(hold.start, hold.end+1)
        if ((track.flags[area] & AIR).any() or track.blocked[area].any()
                or (_distance(track.xy[area[supported[area]], 22]-hold.centre) > 5.).any()):
            continue
        missing = hold.measured[~supported[hold.measured]]
        for run in np.split(missing, np.flatnonzero(np.diff(missing) > 1)+1):
            if not len(run):
                continue
            first, end = int(run[0]), int(run[-1])+1
            path = hold.points[np.searchsorted(hold.measured, run)]
            if commit(track, 22, first, end, path, 2.6, hold.start, hold.release, method):
                track.disputes[run] |= BALL_BIT
                supported[run] = True
        track.flags[area] |= STOP | RESTART
        track.disputes[area[~supported[area]]] |= BALL_BIT
