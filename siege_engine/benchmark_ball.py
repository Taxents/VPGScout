"""Ablate ball sensors on a fixed camera registration, with no tracking labels.

Remove interior HUD data from measurable flights, then rerun the ball solver.
Take a second pass without the two outer exposures of each five-frame window
and score those unused pixels against elevated and flat projections. This is
sensor consistency on recorded inputs, not accuracy against human annotations.
Use --reference with a previous audit directory to freeze its challenge rows
and measurements. Every comparison must use identical sensor and pose data.
With --occlusion alternating, hide alternate HUD rows throughout each fixture
and score the original challenge positions on that sample grid.
With --occlusion flank, hide one whole side of each selected window and
score only the three held measurements closest to the surviving side.
With --occlusion rapid, hide thirteen HUD rows beside a fast three-centre
flight and retain the next two to five actual depth pairs as test targets.
With --occlusion panel, withhold ball scores in the lower screen strip
and compare the resulting tracks with paired, unambiguous original HUD peaks.
"""
from argparse import ArgumentParser
from collections import Counter
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from .benchmark_tracking import DEFAULT, inputs
from .tracking import association, ball, ball_flight, ball_motion
from .tracking.repair import temporal
from .tracking.timeline import AIR, CAMERA_OK, CUT, ESTIMATE, LIVE, PHASE, RESTART, STOP, Timeline, checksum
from .vision.observations import Observations

# Distinct VODs excluded from calibration and from the seven fresh captures.
ARCHIVED_CONTROL = (1654167, 1654178, 1657983, 1664549, 1664557, 1664610)


def registration(saved, obs):
    """Reuse only pose, clock and eligibility, never saved ball or actor slots."""
    if (len(saved.pts) != len(obs.live) or not np.array_equal(saved.live, obs.live)
            or any(saved.meta.get(k) != obs.meta.get(k) for k in ("match_id", "vod", "start_us"))):
        raise ValueError("Camera registration belongs to another fixture or clock")
    if obs.meta["clock"] != "legacy_grid":
        present = obs.pts[2::5] != np.iinfo(np.int64).min
        if (saved.meta["timebase"] != obs.meta["timebase"]
                or saved.meta.get("origin_pts") != obs.meta.get("origin_pts")
                or not np.array_equal(obs.pts[2::5][present], saved.pts[present])):
            raise ValueError("Unbound presentation timestamps")
    result = Timeline.empty(saved.meta["match_id"], saved.pts.copy(), saved.meta["timebase"],
                            origin_pts=saved.meta.get("origin_pts", saved.pts[0]),
                            misregistered_hud=saved.meta.get("misregistered_hud", []))
    result.flags[:] = saved.flags & (LIVE | CUT | CAMERA_OK | PHASE | RESTART | STOP)
    if saved.meta.get("pitch_metric"):
        from .tracking.pitch import raw_camera
        result.camera[:] = raw_camera(saved)
    else:
        result.camera[:] = saved.camera
    if saved.yaw is not None:
        result.yaw = saved.yaw.copy()
    return result


def _optical(track, obs):
    """Compare the two untouched pixels between adjacent selected air samples."""
    usable = ((track.flags & AIR) != 0) & np.isfinite(track.z) & track.supported[:, 22]
    rows = np.flatnonzero(usable[:-1] & usable[1:] & ~ball.boundaries(track)[1:])
    if not len(rows):
        return Counter()
    ix = 5*rows[:, None] + np.array([4, 5])
    start, stop = obs.pts[5*rows+2, None], obs.pts[5*rows+7, None]
    at = obs.pts[ix]
    valid = (at > start) & (at < stop) & (start != np.iinfo(np.int64).min)
    offset = np.where(valid, at, 0) - np.where(valid, start, 0)
    duration = np.where(valid, stop, 1) - np.where(valid, start, 0)
    u = offset/duration

    def blend(x):
        return x[rows, None] + (x[rows+1]-x[rows])[:, None]*u[..., None]

    xy = blend(track.xy[:, 22])
    z = blend(track.z[:, None])[..., 0]
    pose = blend(track.pose())
    xyz = np.concatenate((xy, z[..., None]), axis=2)
    wins, present = ball_flight._checks(xyz, pose, obs.ball[ix], valid)
    pixels = obs.ball[ix]

    def distance(height):
        predicted = ball_flight.project(xy, height, pose)
        delta = np.linalg.norm(predicted[..., None, :]-pixels[..., :2], axis=-1)
        return np.where(pixels[..., 2] >= .55, delta, np.inf).min(2)

    elevated = distance(z)
    flat = distance(np.zeros_like(z))
    losses = present & (flat+5. < elevated) & (flat <= 15.)
    return Counter(available=int(present.sum()), optical_air=int(wins.sum()),
                   optical_flat=int(losses.sum()), tied_or_missed=int((present & ~wins & ~losses).sum()))


def _solve(geom, obs):
    trial = copy.deepcopy(geom)
    ball.recover(trial, obs, fresh=True)
    if trial.summary()["ball_jumps"]:
        raise AssertionError("Infeasible ball step")
    if not np.array_equal((trial.flags & AIR) != 0, np.isfinite(trial.z)):
        raise AssertionError("Elevation without a supported flight")
    return trial


def _fingerprint(geom, obs):
    """Bind challenges to all inputs that can affect this optical test."""
    metadata = [geom.meta, obs.meta.get("clock"), obs.meta["timebase"]]
    digest = hashlib.sha256(json.dumps(metadata, sort_keys=True, allow_nan=False).encode())
    for item in (geom.pts, geom.flags, geom.camera, obs.pts, obs.ball,
                 obs.bodies, obs.radar, obs.edge_ball):
        if item is None:
            digest.update(b"absent")
        else:
            digest.update(str((item.shape, item.dtype.str)).encode())
            digest.update(np.ascontiguousarray(item).view(np.uint8))
    if geom.yaw is not None:
        digest.update(str((geom.yaw.shape, geom.yaw.dtype.str)).encode())
        digest.update(np.ascontiguousarray(geom.yaw).view(np.uint8))
    if obs.cross_ball is not None:
        digest.update(b"cross_ball")
        digest.update(str((obs.cross_ball.shape, obs.cross_ball.dtype.str)).encode())
        digest.update(np.ascontiguousarray(obs.cross_ball).view(np.uint8))
    return digest.hexdigest()


def _blind_hud(obs, hidden, *, keep_players=False):
    """Hide all readings of those physical glyphs, including every subframe."""
    blind = replace(obs, radar=obs.radar.copy())
    if keep_players:
        blind.radar[hidden, :, 4] = 0
    else:
        blind.radar[hidden] = 0
    if obs.edge_ball is not None:
        blind.edge_ball = obs.edge_ball.copy()
        blind.edge_ball[hidden] = 0.
    if obs.cross_ball is not None:
        blind.cross_ball = obs.cross_ball.copy()
        blind.cross_ball.reshape(len(obs.live), 5, 6, 6)[hidden] = 0
    return blind


def _challenge(geom, obs):
    # Select challenges with a measured footprint and a compatible ray.
    c = ball.candidates(obs, geom)
    ball_motion.reject_pitch_marks(c, np.zeros_like(c.quality), obs)
    base = ball_flight.proposals(geom, obs, c)
    measured = ((base.slot >= ball.N_IMAGE) & (base.slot < ball.N_IMAGE+ball.N_RADAR)
                & (base.z > 1.) & ~geom.blocked)
    hold = np.zeros_like(measured)
    boundaries = ball.boundaries(geom)
    windows = 0
    for a, b in ball.runs(measured):
        if b-a < 6 or boundaries[a+1:b].any():
            continue
        length = min(8, b-a-2)
        start = a+(b-a-length)//2
        hold[start:start+length] = True
        windows += 1
    return dict(measured=int(measured.sum()), windows=windows, rows=np.flatnonzero(hold).tolist(),
                xyz=np.column_stack((base.xy[hold], base.z[hold])).tolist(),
                sensor_sha=_fingerprint(geom, obs))


def _reference(geom, obs, target):
    """Previously observed readings are test targets, never solver inputs."""
    if target["sensor_sha"] != _fingerprint(geom, obs):
        raise ValueError("Frozen challenge belongs to different measurements or registration")
    n = len(geom.pts)
    rows = target["rows"]
    if (len(rows) > n or any(type(t) is not int or t < 0 or t >= n for t in rows)
            or any(a >= b for a, b in zip(rows, rows[1:]))):
        raise ValueError("Invalid challenge rows")
    held = np.zeros(n, bool)
    held[rows] = True
    sections = list(ball.runs(held))
    cuts = ball.boundaries(geom)
    if (len(sections) != target["windows"] or not len(rows) <= target["measured"] <= n
            or np.any(geom.blocked & held)
            or any(not 4 <= b-a <= 8 or cuts[a:b].any() for a, b in sections)):
        raise ValueError("Invalid challenge windows")
    xyz = np.asarray(target["xyz"], dtype=np.float32)
    if not len(rows) and xyz.shape == (0,):
        xyz = xyz.reshape(0, 3)
    if (xyz.shape != (len(rows), 3) or not np.isfinite(xyz).all()
            or not ball.in_bounds(xyz[:, :2]).all() or (xyz[:, 2] <= 1.).any()
            or (xyz[:, 2] >= 16.).any()):
        raise ValueError("Invalid challenge coordinates")
    return held, xyz


def _occlude(geom, hold, xyz, mode):
    """Choose one deterministic mask on the original challenge positions."""
    if mode == "interior":
        return hold, hold, xyz
    if mode == "alternating":
        hidden = np.arange(len(hold)) % 2 == 1
        probe = hold & hidden
        return hidden, probe, xyz[probe[hold]]
    if mode != "flank":
        raise ValueError("Invalid ball occlusion mode")
    # Hide the first or last three measured points, plus twelve adjacent
    # exposures outside the original target window. Keep a buffer between
    # challenges so a later one cannot remove an earlier one's control.
    hidden = np.zeros_like(hold)
    probe = np.zeros_like(hold)
    cuts = ball.boundaries(geom)
    for i, (a, b) in enumerate(ball.runs(hold)):
        if b-a < 6:
            continue
        if i % 2:
            lo, hi = max(0, a-12), a+3
        else:
            lo, hi = b-3, min(len(hold), b+12)
        if cuts[lo+1:hi].any() or hidden[max(0, lo-8):hi+8].any():
            continue
        hidden[lo:hi] = True
        if i % 2:
            probe[a:a+3] = True
        else:
            probe[b-3:b] = True
    return hidden, probe, xyz[probe[hold]]


def _panel_challenge(geom, obs):
    """Match raw observations in the lower strip before the solver runs.

    Select on the full-frame peak, not calibrated choices. The display
    overlay masks these peaks during ordinary camera association. The target
    is the independent radar position. Include its immediate neighborhood
    in the outage, without crossing scene or play-state boundaries.
    """
    c = ball.candidates(obs, geom)
    n = len(geom.pts)
    x, y, confidence = obs.ball[2::5].transpose(2, 0, 1)
    strip = (x > 326) & (x < 634) & (y > 403) & (y < 506.)
    visible = ((confidence > .72) & (c.frozen < 4) & strip & ball.in_bounds(c.ray_world))
    k = ball.N_IMAGE
    radar = c.xy[:, k:]
    quality = c.quality[:, k:]
    reliable = (quality > .68) & (c.conflict < .44)
    delta = np.linalg.norm(c.xy[:, :k, None]-radar[:, None], axis=3)
    agree = visible[:, :, None] & reliable[:, None] & (delta < 1.6)
    weight = confidence[:, :, None]*quality[:, None]*np.exp(-.5*(delta/1.35)**2)
    rank = np.where(agree, weight, 0.).max(1)
    rows = np.arange(n)
    choice = rank.argmax(1)
    xy = radar[rows, choice]
    best = rank[rows, choice]
    far = np.linalg.norm(radar-xy[:, None], axis=2) > 3.
    second = np.where(far, rank, 0.).max(1)
    measured = ((best > .32) & (second < .65*best) & ~geom.blocked & (geom.camera[:, 3] < 1.65))
    seen = visible.any(1) & ~geom.blocked
    hidden = seen.copy()
    for lag in (1, 2):
        same = c.group[lag:] == c.group[:-lag]
        hidden[lag:] |= same & seen[:-lag]
        hidden[:-lag] |= same & seen[lag:]
    return dict(kind="panel", rows=rows[measured].tolist(), xy=xy[measured].tolist(),
                hidden=rows[hidden].tolist(), sensor_sha=_fingerprint(geom, obs))


def _panel_assess(geom, obs, reference, collect, key):
    current = _panel_challenge(geom, obs)
    if reference is not None and current != reference:
        raise ValueError("Frozen panel challenge has different measurements or targets")
    if collect is not None:
        collect[key] = current
    rows = np.asarray(current["rows"], dtype=int)
    hidden = np.asarray(current["hidden"], dtype=int)
    truth = np.asarray(current["xy"], dtype=float).reshape(-1, 2)
    trial = _solve(geom, _blind_hud(obs, hidden, keep_players=True))
    panel = np.zeros(len(geom.pts), bool)
    for slot, start, stop, _, _, method in trial.repairs:
        if slot == 22 and method == 9:
            panel[start:stop] = True
    if np.any((trial.source[panel, 22] != ESTIMATE) | ~trial.ball_disputed[panel]):
        raise AssertionError("Occluded trajectories acquired observation or contact credit")
    error = np.linalg.norm(trial.xy[rows, 22]-truth, axis=1)
    supported = trial.supported[rows, 22]
    d = error[supported]
    check = panel[rows]
    counts = Counter(masked=len(rows), hidden_hud=len(hidden), recovered=len(d),
                     within_2_5m=int((d < 2.5).sum()), beyond_6m=int((d > 6).sum()),
                     wrong_flat_direct=int((trial.direct[rows, 22] & (error > 6)).sum()),
                     panel_estimates=int(panel.sum()), panel_checked=int(check.sum()),
                     panel_within_2_5m=int((check & (error < 2.5)).sum()),
                     panel_beyond_6m=int((check & (error > 6)).sum()))
    return counts, d.tolist(), []


def _rapid_challenge(geom, obs):
    """Hide the HUD after three short-flight witnesses or before three arrivals."""
    from .tracking import ball_fast

    c = ball.candidates(obs, geom)
    ball_motion.reject_pitch_marks(c, np.zeros_like(c.quality), obs)
    flight = ball_flight.proposals(geom, obs, c)
    starts, _, _ = ball_fast.windows(geom, obs, c)
    measured = ((flight.slot >= ball.N_IMAGE) & (flight.slot < ball.N_IMAGE+ball.N_RADAR)
                & (flight.z > 1.3) & ~geom.blocked)
    used = np.zeros_like(measured)
    selected = np.zeros_like(measured)
    hidden = np.zeros_like(measured)
    windows = []
    n = len(used)
    for t in starts:
        for sign in (1, -1):
            end = int(t[2 if sign > 0 else 0])
            following = end+sign*np.arange(1, 6)
            if used[end] or (following < 0).any() or (following >= n).any():
                continue
            available = measured[following] & (c.group[following] == c.group[end])
            target = following[np.logical_and.accumulate(available)]
            if len(target) < 2:
                continue
            remove = end+sign*np.arange(1, 14)
            remove = remove[(remove >= 0) & (remove < n)]
            if used[remove].any() or used[t].any():
                continue
            used[max(0, end-25):end+26] = True
            hidden[remove] = True
            selected[target] = True
            windows.append([end, sign, len(target)])
    xyz = np.column_stack((flight.xy[selected], flight.z[selected]))
    return dict(kind="rapid", windows=windows, rows=np.flatnonzero(selected).tolist(),
                xyz=xyz.tolist(), hidden=np.flatnonzero(hidden).tolist(),
                sensor_sha=_fingerprint(geom, obs))


def _rapid_assess(geom, obs, reference, collect, key):
    target = _rapid_challenge(geom, obs) if reference is None else reference
    if target.get("kind") != "rapid" or target.get("sensor_sha") != _fingerprint(geom, obs):
        raise ValueError("Frozen rapid-flight challenge has different inputs")
    n = len(geom.pts)
    hold, hidden, protected = np.zeros((3, n), bool)
    boundaries = ball.boundaries(geom)
    for end, sign, length in target["windows"]:
        if (any(type(x) is not int for x in (end, sign, length))
                or sign not in (-1, 1) or not 2 <= length <= 5):
            raise ValueError("Invalid rapid-flight mask")
        witness = end-sign*np.arange(3)
        check = end+sign*np.arange(1, length+1)
        full = np.r_[witness, check]
        if (full.min() < 0 or full.max() >= n or geom.blocked[full].any()
                or boundaries[full.min()+1:full.max()+1].any() or hidden[full].any()):
            raise ValueError("Incompatible rapid-flight witnesses")
        remove = end+sign*np.arange(1, 14)
        remove = remove[(remove >= 0) & (remove < n)]
        if protected[remove].any() or protected[witness].any():
            raise ValueError("Overlapping rapid-flight witnesses")
        protected[full] = True
        hidden[remove] = True
        hold[check] = True
    if (any(type(x) is not int for x in (*target["rows"], *target["hidden"]))
            or target["rows"] != np.flatnonzero(hold).tolist()
            or target["hidden"] != np.flatnonzero(hidden).tolist()):
        raise ValueError("Rapid-flight rows differ from their windows")
    xyz = np.asarray(target["xyz"], float)
    if xyz.shape == (0,):
        xyz = xyz.reshape(0, 3)
    if (xyz.shape != (hold.sum(), 3) or not np.isfinite(xyz).all()
            or not ball.in_bounds(xyz[:, :2]).all() or (xyz[:, 2] <= 1.3).any()
            or (xyz[:, 2] >= 16.).any()):
        raise ValueError("Invalid rapid-flight targets")
    if collect is not None:
        collect[key] = target
    trial = _solve(geom, _blind_hud(obs, hidden))
    air = (trial.flags[hold] & AIR) != 0
    direct = trial.direct[hold, 22]
    if (air & direct).any():
        raise AssertionError("A hidden footprint acquired direct credit")
    xy = np.linalg.norm(trial.xy[hold, 22]-xyz[:, :2], axis=1)
    dz = abs(trial.z[hold]-xyz[:, 2])
    active = trial.supported[hold, 22]
    counts = Counter(windows=len(target["windows"]), masked=int(hold.sum()),
                     hidden_hud=int(hidden.sum()), recovered=int(active.sum()), lifted=int(air.sum()),
                     within_2_5m=int((active & (xy < 2.5)).sum()),
                     within_xyz=int((air & (xy < 2.5) & (dz < 1.25)).sum()),
                     beyond_6m=int((active & (xy > 6.)).sum()),
                     lifted_beyond_6m=int((air & (xy > 6.)).sum()),
                     wrong_flat_direct=int((direct & (xy > 6.)).sum()))
    return counts, xy[active].tolist(), dz[air].tolist()


def assess(saved, obs, *, reference=None, collect=None, occlusion="interior"):
    geom = registration(saved, obs)
    if occlusion == "rapid":
        return _rapid_assess(geom, obs, reference, collect, str(saved.meta["match_id"]))
    if occlusion == "panel":
        return _panel_assess(geom, obs, reference, collect, str(saved.meta["match_id"]))
    if reference is None:
        reference = _challenge(geom, obs)
    hold, xyz = _reference(geom, obs, reference)
    if collect is not None:
        collect[str(saved.meta["match_id"])] = reference
    hidden, hold, xyz = _occlude(geom, hold, xyz, occlusion)
    counts = Counter(measured=reference["measured"], windows=sum(1 for _ in ball.runs(hold)),
                     masked=int(hold.sum()), hidden_hud=int(hidden.sum()))

    # Ensure no outer subframe influences ranking, carrier or candidate scores.
    blind = replace(obs, ball=obs.ball.copy())
    blind.ball[0::5] = 0.
    blind.ball[4::5] = 0.
    counts.update(_optical(_solve(geom, blind), obs))
    if not hold.any():
        return counts, [], []

    trial = _solve(geom, _blind_hud(obs, hidden))
    recovered = hold & ((trial.flags & AIR) != 0)
    if np.any(trial.source[recovered, 22] != ESTIMATE):
        raise AssertionError("Masked HUD recovery acquired direct credit")
    error = np.linalg.norm(trial.xy[hold, 22]-xyz[:, :2], axis=1)
    d = error[recovered[hold]]
    dz = np.abs(trial.z[recovered]-xyz[recovered[hold], 2])
    counts.update(recovered=len(d), within_2_5m=int((d < 2.5).sum()),
                  beyond_6m=int((d > 6).sum()), height_within_1m=int((dz < 1).sum()),
                  unsupported=int((hold & ~trial.supported[:, 22]).sum()),
                  flat_or_uncertain=int((hold & trial.supported[:, 22] & ~recovered).sum()),
                  wrong_flat_direct=int((trial.direct[hold, 22] & (error > 6)).sum()))
    return counts, d.tolist(), dz.tolist()


def _cohort(records, collect, reference=None, occlusion="interior"):
    total = Counter()
    report, distances, heights = {}, [], []
    for track, obs in records:
        mid = track.meta["match_id"]
        key = str(mid)
        if key in collect or (reference is not None and key not in reference):
            raise ValueError("Missing or repeated challenge fixture")
        target = None if reference is None else reference[key]
        if reference is not None and not isinstance(target, dict):
            raise ValueError("Missing frozen measurements")
        counts, xy, z = assess(track, obs, reference=target, collect=collect, occlusion=occlusion)
        report[mid] = dict(counts)
        total.update(counts)
        distances.extend(xy)
        heights.extend(z)
        print(mid, dict(counts), flush=True)
    if reference is not None and set(reference) != set(collect):
        raise ValueError("Incomplete challenge cohort")
    merged = dict(total)
    if distances:
        for name, values in (("xy", distances), ("z", heights)):
            if not values:
                continue
            merged[name+"_p50_p95_max"] = np.percentile(values, [50, 95, 100]).tolist()
    print("total", merged, flush=True)
    return dict(total=merged, by_fixture=report)


def audit(folder, name, sensors, poses, reference=None, occlusion="interior"):
    folder = folder.resolve(strict=True)
    out = folder/name
    if not name or out.resolve().parent != folder:
        raise ValueError("Choose a new report directory")
    controls = {"current": {}, "archived_control": {}}
    frozen = dict.fromkeys(controls)
    reference_sha = None
    if reference is not None:
        if not reference or (folder/reference).resolve().parent != folder:
            raise ValueError("Choose a prior benchmark directory")
        raw = (folder/reference/"challenges.json").read_bytes()
        frozen = json.loads(raw)
        if set(frozen) != set(controls) or not all(isinstance(v, dict) for v in frozen.values()):
            raise ValueError("Invalid challenge cohort")
        reference_sha = hashlib.sha256(raw).hexdigest()
        prior = json.loads((folder/reference/"result.json").read_bytes())
        if reference_sha != prior.get("challenge_sha"):
            raise ValueError("Frozen challenge data differs from its audit")
    out.mkdir(exist_ok=False)
    files = sorted((folder/sensors).glob("*.npz"))
    if not files:
        raise ValueError("No matching sensor files")
    archive_index = json.loads((folder/"tracks-ref/index.json").read_bytes())
    split = json.loads(association.MODEL.read_bytes())["split"]

    def control():
        for mid in ARCHIVED_CONTROL:
            if split.get(str(mid)) != "validation":
                raise ValueError("Archived control overlaps model development")
            saved, obs, peaks = inputs(folder, mid, archive_index[str(mid)])
            yield saved, temporal(obs, peaks)

    fresh = ((Timeline.load(folder/poses/p.name), Observations.load(p)) for p in files)
    data = dict(sensors=sensors, poses=poses, calibration_sha=checksum(association.MODEL),
                reference=reference, reference_sha=reference_sha, occlusion=occlusion,
                current=_cohort(fresh, controls["current"], frozen["current"], occlusion),
                archived_control=_cohort(control(), controls["archived_control"],
                                         frozen["archived_control"], occlusion))
    with (out/"challenges.json").open("x", encoding="utf-8", newline="") as target:
        json.dump(controls, target, allow_nan=False, sort_keys=True, separators=(",", ":"))
    data["challenge_sha"] = checksum(out/"challenges.json")
    if reference_sha is not None and data["challenge_sha"] != reference_sha:
        raise ValueError("Challenge data drifted during replay")
    with (out/"result.json").open("x", encoding="utf-8") as report:
        json.dump(data, report, indent=2, allow_nan=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=DEFAULT)
    cli.add_argument("--name", required=True)
    cli.add_argument("--sensors", default="full08")
    cli.add_argument("--poses", default="fresh07a")
    cli.add_argument("--reference", help="Prior audit directory under --folder with frozen challenges")
    cli.add_argument("--occlusion", choices=("interior", "flank", "panel", "rapid", "alternating"), default="interior")
    args = cli.parse_args()
    with threadpool_limits(limits=1):
        audit(args.folder, args.name, args.sensors, args.poses, args.reference, args.occlusion)

