"""Short optical continuation of a loft after the footprint sensor drops out.

Fit one 3D quadratic to measured depth pairs and the actual image bearings.
The first and last image exposures bound the fit. There is no projected
position without an observed ray, and no direct credit beyond HUD evidence.
"""
from __future__ import annotations

import numpy as np

from .ball import N_IMAGE, N_RADAR, camera_origin, in_bounds, lift
from .ball_continuation import _ground
from .ball_flight import _checks, project
from .ball_motion import _distance


def _basis(seconds):
    return np.stack((np.ones_like(seconds), seconds, .5*seconds**2), axis=-1)


def _joint(track, c, seed, rows, rays, measured, seconds, direction):
    """Solve the ray and footprint constraints together with two weak priors.

    The ground-plane intersection of a camera bearing is q. Its footprint
    at height z is q + (origin - q) * z / camera_height. This gives two
    linear equations per observed ray in the nine path coefficients.
    """
    _, _, xyz, w, _ = seed
    design = _basis(seconds)
    pose = track.pose(rows)
    origin, top = camera_origin(pose)
    floor = c.ray_world[rows, rays]
    pointing = (origin-floor)/top[:, None]
    matrix = np.kron(design, np.eye(3)).reshape(len(rows), 3, 9)
    optics = matrix[:, :2]-pointing[:, :, None]*matrix[:, 2:3]
    actual = rows[measured]
    data = xyz[actual]
    weight = np.sqrt(w[actual, None])*np.array([1.45, 1.45, 2.4])
    prior = np.diag([.30, .30, .28])
    # The transverse error is in metres. Convert its scale to match the
    # local image magnification so that a near-side 15-pixel error cannot
    # hide behind a small metric residual.
    optical_weight = np.clip(.125/pose[:, 2], .85, 1.65)
    weighted = optics*optical_weight[:, None, None]
    A = np.vstack((weighted.reshape(-1, 9), (matrix[measured]*weight[:, :, None]).reshape(-1, 9),
                   np.pad(prior, ((0, 0), (6, 0)))))
    values = np.r_[(floor*optical_weight[:, None]).ravel(), (data*weight).ravel()]
    velocity = (data[-1, :2]-data[0, :2])/(seconds[measured][-1]-seconds[measured][0])
    drag = np.clip(-direction*.22*velocity, -4.5, 4.5)
    # Optical depth is weakly observed along the ray. Require similar
    # footprints under both a free horizontal prior and a deceleration prior.
    priors = np.array([[0., 0., -6.], [*drag, -10.]]).T
    rhs = np.vstack((np.repeat(values[:, None], 2, axis=1), prior @ priors))
    fits = np.linalg.lstsq(A, rhs, rcond=None)[0].T.reshape(2, 3, 3)
    fit = np.mean(fits, axis=0)
    sensitivity = design @ (fits[0]-fits[1])
    path = design @ fit
    return fit, path, sensitivity


def _check(track, obs, c, seed, held, history, actual, following, j, direction):
    ray, _, xyz, _, _ = seed
    clock = track.time
    rows = np.concatenate((history, following))
    after = np.arange(len(history), len(rows))
    use = np.isin(rows, actual)
    chosen = j[rows].copy()
    chosen[use] = ray[actual]
    seconds = (clock[rows]-clock[history[-1]])*direction
    fit, path, limits = _joint(track, c, seed, rows, chosen, use, seconds, direction)
    difference = path[use]-xyz[actual]
    velocity = fit[1]+fit[2]*seconds[:, None]
    speed = _distance(velocity[:, :2])
    if (not 2.5 < -fit[2, 2] < 22. or _distance(fit[2, :2]) > 9.
            or speed.max() > 41. or speed.min() < 3.5
            or np.max(abs(velocity[:, 2])) > 18.
            or not in_bounds(path[:, :2]).all() or path[:, 2].min() < .55
            or path[:, 2].max() > 15.8 or _distance(difference[:, :2]).max() > 1.55
            or abs(difference[:, 2]).max() > .83
            or _distance(limits[after, :2]).max() > 1.4
            or abs(limits[after, 2]).max() > .6):
        return
    pose = track.pose(rows)
    predicted = project(path[:, :2], path[:, 2], pose)
    residual = _distance(predicted-obs.ball[5*rows+2, chosen, :2])
    if residual[after].max() > 11. or np.median(residual) > 10.:
        return
    at, held_pose, valid, pixels = held
    sample_time = (at[following]-clock[history[-1]])*direction
    phase = _basis(sample_time) @ fit
    agree, seen = _checks(phase, held_pose[following], pixels[following], valid[following])
    if not agree.any(1).all() or agree.sum() < max(3, .72*seen.sum()):
        return
    points = path[after, :2]
    h, error = lift(c.ray_world[following, chosen[after]], pose[after], points)
    if (np.max(abs(h-path[after, 2])) > .65 or np.max(error) > 1.1
            or np.min(h) < 1.25 or np.max(h) > 16.):
        return
    return points, h, chosen[after]


def _measured_rays(track, c, result, history, following):
    """Choose optical bearings near the observed outgoing trajectory.

    The short velocity forecast only narrows the search. It is not a data
    point in the fit. A missing exposure stays absent, including in the
    middle of a sequence with a measurable ray on either side.
    """
    clock = track.time
    a, b = history[-min(4, len(history))], history[-1]
    elapsed = (clock[following]-clock[b])
    u = elapsed/(clock[b]-clock[a])
    dt = np.abs(elapsed)
    point = result.xy[b]+(result.xy[b]-result.xy[a])*u[:, None]
    z = result.z[b]+(result.z[b]-result.z[a])*u-3.5*dt*(dt+abs(clock[b]-clock[a]))
    h, err = lift(c.ray_world[following], track.pose(following)[..., None, :], point[:, None])
    ok = ((c.ray_q[following] > .45) & (c.confidence[following, :N_IMAGE] > .67)
          & (c.frozen[following] < 3) & (h > .2) & (h < 18.)
          & (err < (2.+6.*dt**2)[:, None]) & (abs(h-z[:, None]) < (1.85+4.*dt**2)[:, None]))
    score = c.ray_q[following]*np.exp(-.5*(err/1.6)**2-.5*((h-z[:, None])/2.3)**2)
    chosen = np.where(ok, score, 0.).argmax(1)
    seen = ok.any(1)
    keep = seen & (np.cumsum(~seen) <= 1)
    return following[keep], chosen[keep]


def apply(track, obs, c, seed, held, result):
    ray, slot, xyz, weight, conflict = seed
    valid = result.slot >= 0
    direct = (valid & (result.slot == slot) & (result.ray == ray)
              & (result.slot < N_IMAGE+N_RADAR) & (weight > .39))
    if direct.sum() < 3:
        return
    n = len(valid)
    chosen = c.ray_q.argmax(1)
    j = np.where(valid, result.ray, chosen)
    usable = (~conflict & ~track.blocked & (track.camera[:, 3] < 1.65) & ~result.depth_gap)
    ground = np.zeros(n, bool)
    test = np.flatnonzero(usable & ~valid)
    ground[test] = _ground(c, test)
    proposals = []
    clock = track.time
    for direction in (-1, 1):
        for end in np.flatnonzero(direct & (result.z > 2.4)):
            if not (0 <= end+direction < n) or valid[end+direction]:
                continue
            past = end-direction*np.arange(14)
            past = past[(past >= 0) & (past < n)]
            history = past[np.logical_and.accumulate(valid[past] & (c.group[past] == c.group[end]))][::-1]
            actual = history[direct[history]]
            if (len(actual) < 3 or len(history) < 4
                    or abs(clock[actual[0]]-clock[end]) < .47):
                continue
            following = end+direction*np.arange(1, 6)
            following = following[(following >= 0) & (following < n)]
            ok = ((c.group[following] == c.group[end]) & ~valid[following]
                  & ~ground[following] & usable[following] & (weight[following] < .39))
            following = following[np.logical_and.accumulate(ok)]
            if len(following) < 2:
                continue
            following, angle = _measured_rays(track, c, result, history, following)
            j[following] = angle
            for length in range(len(following), 1, -1):
                t = following[:length]
                match = _check(track, obs, c, seed, held, history, actual, t, j, direction)
                if match is not None:
                    proposals.append((t, actual, *match))
                    break
    merge(c, result, proposals)


def merge(c, result, proposals):
    """Apply optical tails from a frozen set of depth pairs in both directions."""
    used = np.zeros(len(result.slot), bool)
    for t, actual, xy, z, rays in proposals:
        # Two supported arcs approaching each other can belong to distinct
        # touches. Neither may settle a materially different competing fit.
        collision = used[t] & ((_distance(result.xy[t]-xy) > 1.35) | (abs(result.z[t]-z) > .6))
        if collision.any():
            bad = t[collision]
            result.uncertainty[bad] = True
            result.slot[bad] = result.ray[bad] = -1
            result.xy[bad] = result.z[bad] = np.nan
            result.score[bad] = 0.
            result.depth_gap[bad] = True
            result.anchors[bad] = -1
            continue
        take = ~used[t]
        at = t[take]
        used[at] = True
        result.slot[at] = N_IMAGE+N_RADAR
        result.ray[at] = rays[take]
        result.xy[at] = xy[take]
        result.z[at] = z[take]
        result.score[at] = .57+.08*c.ray_q[at, rays[take]]
        result.anchors[at] = sorted((int(actual[0]), int(t[-1])))
