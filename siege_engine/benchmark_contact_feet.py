"""Challenge 15 Hz camera boots against the original FC 27 Clubs ball clock.

A fresh input manifest is JSONL with relative source and timeline paths, their
SHA256 digests (source_sha, sha), mid and optional holdout. Archive inputs use
the checksum-verified prior source reader. Only a new private report is written.
The rates measure sensor consistency, never account or action accuracy.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from .benchmark_contacts import _archives
from .benchmark_tracking import DEFAULT
from .scouting import contact, contact_motion, goal_motion
from .tracking.ball import ground
from .tracking.timeline import Timeline, checksum
from .vision.observations import Observations


def _read_inputs(folder, manifest):
    seen = set()
    for line in manifest.read_text(encoding="utf-8-sig").splitlines():
        row = json.loads(line)
        mid = row["mid"]
        sensor, timeline = ((folder/row[k]).resolve(strict=True) for k in ("source", "timeline"))
        if (type(mid) is not int or mid <= 0 or mid == 1658021 or mid in seen
                or not sensor.is_relative_to(folder) or not timeline.is_relative_to(folder)
                or checksum(sensor) != row["source_sha"] or type(row.get("holdout", False)) is not bool):
            raise ValueError("Invalid or unbound contact fixture")
        seen.add(mid)
        track = Timeline.load(timeline, row["sha"])
        obs = Observations.load(sensor)
        if (track.meta["match_id"] != mid or obs.contact_feet is None
                or not np.array_equal(track.live, obs.live)):
            raise ValueError("Contact pilot has mismatched timeline or no inter-tick camera")
        group = "holdout" if row.get("holdout") else "fresh"
        yield group, mid, track, obs, None, dict(sensor=row["source_sha"], track=row["sha"])
    if not seen:
        raise ValueError("Empty contact manifest")


def _blank(trace):
    """Do not reuse previous ownership labels in a perturbed trial."""
    return replace(trace, readings=None, owner=np.full_like(trace.owner, -1),
                   ball=np.full_like(trace.ball, np.nan))


def _hide(source, legacy, intervals):
    """Remove a real interior exposure of both the boot and the ball."""
    ball, bodies = source.ball.copy(), source.bodies.copy()
    extra = None if legacy else source.contact_feet.copy()
    tests = []
    for part in intervals:
        q, k, j = part.contacts[len(part.contacts)//2]
        ball[q] = 0.
        if legacy:
            bodies[q//2] = 0.
        elif q%5 == 2:
            bodies[q//5] = 0.
        else:
            extra[q] = 0.
        tests.append((part.slot, q, k, j))
    result = replace(source, ball=ball, bodies=bodies)
    if not legacy:
        result = replace(result, contact_feet=extra)
    return result, tests


def _withheld(track, source, view, trace, intervals):
    masked, tests = _hide(source, view.legacy, intervals)
    trial = contact_motion.transitions(track, masked, _blank(trace))
    errors = []
    for slot, q, k, j in tests:
        matches = [r for r in trial if r.first < q < r.last and r.slot == slot]
        if len(matches) != 1:
            continue
        stamps, feet, rays = np.asarray(matches[0].contacts).T
        if q in stamps:
            raise AssertionError("A hidden camera measurement was reused")
        right = int(np.searchsorted(stamps, q))
        a, b = stamps[right-1:right+1]
        if b-a > 4:
            continue

        def boot(bank, stamp, body):
            raw = contact_motion.exposure_feet(bank, stamp, view.legacy)
            return ground(raw[body, :2], view.pose[stamp])

        ratio = (view.times[q]-view.times[a])/(view.times[b]-view.times[a])
        shoe = (1.-ratio)*boot(masked, a, feet[right-1])+ratio*boot(masked, b, feet[right])
        ball = (1.-ratio)*view.floor[a, rays[right-1]]+ratio*view.floor[b, rays[right]]
        errors.append((float(np.linalg.norm(shoe-boot(source, q, k))),
                       float(np.linalg.norm(ball-view.floor[q, j]))))
    return errors


def _adversaries(source, legacy):
    ball = source.ball
    yield "shift_ball", replace(source, ball=np.roll(ball, 89, axis=0))
    grid = ball.reshape((-1, 5, 8, 3))
    perm = grid[:, [3, 0, 2, 4, 1]]
    yield "reordered", replace(source, ball=perm.reshape(ball.shape))
    yield "repeat_centres", replace(source, ball=np.repeat(ball[2::5], 5, axis=0))
    central = np.zeros_like(ball)
    central[2::5] = ball[2::5]
    yield "only_centres", replace(source, ball=central)
    bodies = source.bodies if legacy else source.contact_feet
    used = np.arange(len(bodies)) if legacy else np.flatnonzero((bodies[:, :, 3] > 0).any(1))

    def alter(changed):
        return replace(source, **({"bodies": changed} if legacy else {"contact_feet": changed}))

    def shift(delta):
        displaced = np.roll(bodies, delta, axis=0)
        if not legacy:
            # Preserve the segment-local capture mask on paired inputs.
            displaced[~(bodies[:, :, 3] > 0).any(1)] = 0.
        return displaced

    shuffled = bodies.copy()
    shuffled[used] = bodies[np.random.default_rng(42).permutation(used)]
    yield "shuffle_feet", alter(shuffled)
    reflected = bodies.copy()
    reflected[:, :, 0] = np.where(bodies[:, :, 3] > 0, 960.-bodies[:, :, 0], 0.)
    yield "reflect_feet", alter(reflected)
    if not legacy:
        duplicated = bodies.copy()
        duplicated[:, 1] = duplicated[:, 0]
        yield "duplicate_primary", alter(duplicated)
        local = bodies.copy()
        ix = used[:len(used)//6*6].reshape(-1, 6)
        local[ix] = bodies[ix[:, [2, 5, 4, 0, 3, 1]]]
        yield "reorder_local_feet", alter(local)
    yield "shift_feet", alter(shift(-45 if legacy else -90))
    combined = alter(shift(45 if legacy else 90))
    if not legacy:
        combined = replace(combined, bodies=np.roll(source.bodies, 18, axis=0))
    yield "shift_both", replace(combined, ball=np.roll(ball, 90, axis=0))


def _counts(intervals):
    arms = [leg for item in intervals for leg in (item.approach, item.departure) if leg is not None]
    return Counter(intervals=len(intervals), contacts=sum(len(x.contacts) for x in intervals),
                   approaches=sum(x.approach is not None for x in intervals),
                   departures=sum(x.departure is not None for x in intervals),
                   directed=len(arms), overlap=sum(leg.pivot is not None for leg in arms))


def assess(track, source, trace=None, *, challenge=True):
    """Report directed legs separately from unclassified close co-motion."""
    view = goal_motion._view(track, source)
    if trace is None:
        if view.legacy:
            raise ValueError("Archive contact trace is required")
        trace = contact.trace(track, source, view=view)
    pivots = contact_motion.detect(track, source, view=view)
    start = time.perf_counter()
    intervals = contact_motion.transitions(track, source, trace, view=view, pivots=pivots)
    elapsed = time.perf_counter()-start
    counts = _counts(intervals)
    counts.update(matches=1, live=int(track.live.sum()), pivots=len(pivots))
    owner, clash = contact.grounded(track, track.direct, track.contact_blocked, track.boundaries)
    verified = track.direct & ((track.disputes[:, None] & (1 << np.arange(23, dtype=np.uint32))) == 0)
    for part in intervals:
        q = np.array([s[0] for s in part.contacts])
        t = q//5
        j = part.slot
        if (len(q) < 3 or view.times[q[-1]]-view.times[q[0]] < .095
                or np.any(view.group[q] != view.group[q[0]]) or np.all(q%5 == 2)
                or not np.all(verified[t, j] & verified[t, 22]) or np.any(track.contact_blocked[t])
                or np.any(clash[t] | ((owner[t] >= 0) & (owner[t] != j)))
                or np.any((trace.owner[q] >= 0) & (trace.owner[q] != j))):
            raise AssertionError("Contradictory or unmeasured control evidence")
        counts["old_match"] += int(np.count_nonzero(trace.owner[q] == j))
        counts["intermediate"] += int(np.count_nonzero(q%5 != 2))
    controls = {}
    errors = []
    if challenge:
        errors = _withheld(track, source, view, trace, intervals)
        counts.update(hidden=len(intervals), recovered=len(errors),
                      foot_80cm=sum(x < .8 for x, _ in errors),
                      ball_80cm=sum(x < .8 for _, x in errors))
        blank = _blank(trace)
        for label, obs in _adversaries(source, view.legacy):
            trials = contact_motion.transitions(track, obs, blank)
            controls[label] = _counts(trials)
    return counts, controls, errors, elapsed


def _cohorts(folder, manifest, archive):
    if manifest:
        yield from _read_inputs(folder, manifest)
    if archive:
        for mid, track, trace, proof in _archives(folder):
            yield "archive", mid, track, trace.peaks, trace, proof


def run(folder, name, *, manifest=None, archive=False, challenge=True):
    folder = folder.resolve(strict=True)
    out = folder/name
    if not name or out.resolve().parent != folder or not (archive or manifest):
        raise ValueError("Choose checksum-bound input and a new private report name")
    out.mkdir(exist_ok=False)
    summaries, controls = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
    errors, timing, fixtures = defaultdict(list), defaultdict(list), defaultdict(dict)
    with threadpool_limits(limits=1):
        for group, mid, track, source, trace, proof in _cohorts(folder, manifest, archive):
            metrics, null, err, sec = assess(track, source, trace, challenge=challenge)
            summaries[group].update(metrics)
            errors[group].extend(err)
            timing[group].append(sec)
            for label, values in null.items():
                controls[group][label].update(values)
            fixtures[group][mid] = dict(input=proof, counts=metrics, controls=null, after_view_s=sec)
            print(group, mid, dict(metrics), flush=True)
    if archive and len(fixtures["archive"]) != 17:
        raise ValueError("Incomplete archive contact cohort")
    output = dict(challenge=challenge, cohorts={})
    for group in summaries:
        output["cohorts"][group] = dict(
            counts=summaries[group], controls=controls[group], fixtures=fixtures[group],
            after_view_s_p50_p95_max=np.percentile(timing[group], [50, 95, 100]).tolist(),
            foot_ball_m_p50_p95_max=(np.percentile(errors[group], [50, 95, 100], axis=0).tolist()
                                     if errors[group] else []))
    with (out/"result.json").open("x", encoding="utf-8") as file:
        json.dump(output, file, indent=2, allow_nan=False)
    return output


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=DEFAULT)
    cli.add_argument("--name", required=True)
    cli.add_argument("--archive", action="store_true")
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--no-challenge", action="store_true")
    args = cli.parse_args()
    run(args.folder, args.name, manifest=args.manifest, archive=args.archive,
        challenge=not args.no_challenge)
