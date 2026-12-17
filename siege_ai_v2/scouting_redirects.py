"""Camera tests for a missed touch during a 6 Hz control transition.

Fit one constant velocity and two joined velocities to the 30 Hz ball
measurements in pitch coordinates. A sharp turn at the feet of a third
participant can invalidate a proposed direct exchange. It cannot establish
a new touch, a pass completion, an interception or a player identity.
"""
from math import hypot
import numpy as np

from .scouting_actions import DIRECT, SIDES, position, xy
from .scouting_contacts import body_pixel, mix


def ground(pixel, pose, model):
    """Inverse of scouting_contacts.project for a low ball only."""
    x, y, scale = pose[:3]
    u, v = pixel[0]-480, pixel[1]-270
    den = 1+model["lens"]*v
    if den <= .1 or model["ratio"] <= 0 or scale <= 0:
        return
    return (x+u*scale*(105/194)/den, y+v*scale*(68/106)/(model["ratio"]*den))


def measured_path(frames, model, trace, a, b):
    # The 6 Hz clock is centred at 5t+2 in the source camera.
    path = {}
    for i in range(5*a+2, 5*b+3):
        hit = trace.get(i)
        if not hit:
            continue
        t, sub = divmod(i-2, 5)
        f = frames[t]
        g = frames[t+bool(sub)]
        if (not f.get("camera_pose") or not g.get("camera_pose")
                or (sub and g.get("cut"))):
            continue
        pose = mix(f["camera_pose"], g["camera_pose"], sub/5)
        p = ground(hit[0], pose, model)
        if p is not None:
            path[i] = p
    return path


def joined(path, knot):
    """Fit two segments with a shared vertex. No interpolated ball samples."""
    start = [i for i in path if knot-11 <= i < knot]
    end = [i for i in path if knot < i <= knot+11]
    if (len(start) < 3 or len(end) < 3 or start[-1]-start[0] < 3 or end[-1]-end[0] < 3
            or knot-start[-1] > 6 or end[0]-knot > 6):
        return
    times = start+([knot] if knot in path else [])+end
    dt = np.asarray(times, float)-knot
    xy = np.array([path[i] for i in times])
    base = np.column_stack((np.ones(len(dt)), dt))
    design = np.column_stack((np.ones(len(dt)), np.minimum(dt, 0), np.maximum(dt, 0)))
    coeff = np.linalg.lstsq(design, xy, rcond=None)[0]
    residual = np.linalg.norm(design@coeff-xy, axis=1)
    rms = float(np.sqrt(np.mean(residual**2)))
    if rms > .48 or residual.max() > 1.05:
        return
    vertex, incoming, outgoing = coeff
    x, y = np.linalg.norm(incoming), np.linalg.norm(outgoing)
    if min(x, y) < .20 or max(x, y) > 1.50 or min(-dt[0]*x, dt[-1]*y) < 1.95:
        return
    angle = float(np.rad2deg(np.arccos(np.clip(incoming@outgoing/(x*y), -1, 1))))
    if angle < 48:
        return
    simple = base@np.linalg.lstsq(base, xy, rcond=None)[0]
    before = float(np.sqrt(np.mean(np.sum((xy-simple)**2, axis=1))))
    if before < max(.64, 2.4*rms):
        return
    return dict(vertex=vertex, rms=rms, single=before, angle=angle, samples=len(times),
                gap=end[0]-start[-1]-int(knot in path)-1)


def candidate(edge, frames, model, trace, focus):
    if not model or not trace or edge["result"] not in ("change", "transfer", "retained"):
        return
    a, b = edge["release"], edge["received"]
    if not 4 <= b-a <= 28 or edge["flight"] > .45:
        return
    if any((f.get("cut") and i > a) or not f.get("live") or f.get("stop")
           or f.get("supplemental_pose") or not f.get("camera_pose")
           or f["ball"][2] == 7 for i, f in enumerate(frames[a:b+1], a)):
        return
    excluded = {edge["source"], edge["target"]}
    bets = {}
    path = None
    for t in range(a+2, b-1):
        f = frames[t]
        if all(r["ball"][2] in DIRECT for r in frames[t-1:t+2]):
            continue
        # The coarse path is used only to prune distant players. Its inferred
        # bend is deliberately excluded from the fit above.
        location = xy(f["ball"])
        options = [k for k in range(22) if k not in excluded
                   and f[SIDES[k//11]][k%11][3] in DIRECT and k not in f.get("track_dispute", ())
                   and hypot(*(v-w for v, w in zip(position(f, k), location))) < 4.2]
        if not options:
            continue
        if path is None:
            path = measured_path(frames, model, trace, a, b)
        for knot in range(t*5, t*5+5):
            fit = joined(path, knot)
            if not fit:
                continue
            vertex = fit["vertex"]
            feet = []
            for slot in range(22):
                if f[SIDES[slot//11]][slot%11][3] == 7:
                    continue
                foot = ground(body_pixel(f, model, slot), f["camera_pose"], model)
                if foot is not None:
                    feet.append((hypot(foot[0]-vertex[0], foot[1]-vertex[1]), slot))
            feet.sort()
            if len(feet) < 2:
                continue
            distance, slot = feet[0]
            if slot not in options or distance > 1.85 or feet[1][0] < distance+1.25:
                continue
            reads = sum(focus.get(u) == slot for u in range(t, min(t+4, b+1)))
            # Geometry is mandatory. A changing overhead marker is only a
            # supporting signal when the projected foot is less precise.
            if reads < 2 and (distance > 1.20 or fit["angle"] < 65 or fit["gap"] < 1):
                continue
            loss = fit["rms"]+.16*distance
            r = dict(slot=slot, tick=t, frame=knot, samples=fit["samples"],
                     angle=round(fit["angle"], 1), metres=round(distance, 2),
                     residual=round(fit["rms"], 2), straight=round(fit["single"], 2),
                     hidden=fit["gap"], attention=reads, state="possible")
            if slot not in bets or loss < bets[slot][0]:
                bets[slot] = loss, r
    if len(bets) == 1:
        return next(iter(bets.values()))[1]
    if bets:
        return dict(state="ambiguous", alternatives=len(bets))


def protect(edge, frames, model, trace, focus):
    possible = candidate(edge, frames, model, trace, focus)
    if possible:
        edge.update(via=possible, result="unresolved", reason="possible intervening redirection")
    return edge
