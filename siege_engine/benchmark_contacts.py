"""Challenge 30 Hz body-linked impulses on authenticated FC 27 Clubs recordings.

Re-detect after removing one original interior exposure per impulse. Separately
shift the ball stream or disrupt its timing without moving any recorded feet.
Report anonymous detections and linked slots separately. These tests evaluate
sensor consistency and sensitivity, not labelled contact or account accuracy.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from .benchmark_tracking import DEFAULT
from .scouting import contact, contact_motion, goal_motion
from .tracking.timeline import Timeline, checksum
from .vision.observations import Observations


def _unassigned(track):
    return replace(track, source=np.zeros_like(track.source), disputes=np.zeros_like(track.disputes),
                   xy=np.full_like(track.xy, np.nan), z=np.full_like(track.z, np.nan))


def _withhold(track, source, view, physical):
    """Hide a real odd exposure, leaving both fits and the contact camera intact."""
    mid = int(track.meta["match_id"])
    masked = source.ball.copy()
    hidden = []
    for pivot in physical:
        choices = [(i, j) for i, j in pivot.references if abs(i-pivot.exposure) == 3]
        if choices:
            at, ray = choices[(mid+pivot.exposure)%len(choices)]
            masked[at] = 0.
            hidden.append((pivot, at, ray))
    trial = contact_motion.detect(track, replace(source, ball=masked))
    errors = []
    exact = 0
    for old, at, ray in hidden:
        matches = [p for p in trial if abs(p.exposure-old.exposure) <= 2 and p.kind == old.kind
                   and np.linalg.norm(np.asarray(p.xy)-old.xy) < 1.9]
        if len(matches) != 1:
            continue
        event = matches[0]
        exposures, slots = np.asarray(event.references).T
        if at in exposures:
            raise AssertionError("A masked exposure was reused")
        right = np.searchsorted(exposures, at)
        if not 0 < right < len(exposures):
            continue
        a, b = exposures[right-1], exposures[right]
        if b-a > 4 or a < old.exposure < b:
            continue
        point = view.floor[a, slots[right-1]]
        end = view.floor[b, slots[right]]
        u = (view.times[at]-view.times[a])/(view.times[b]-view.times[a])
        errors.append(float(np.linalg.norm(view.floor[at, ray]-(point+(end-point)*u))))
        exact += int(event.exposure == old.exposure)
    return dict(hidden=len(hidden), recovered=len(errors), same_exposure=exact,
                within_80cm=sum(d < .8 for d in errors), beyond_1_5m=sum(d > 1.5 for d in errors)), errors


def assess(track, source, *, challenge=True):
    """No mutation of the original evidence. A slot never stands for an account."""
    view = goal_motion._view(track, source)
    begin = time.perf_counter()
    physical = contact_motion.detect(track, source, view=view)
    elapsed = time.perf_counter()-begin
    direct = track.direct
    assigned, _ = contact.grounded(track, direct, track.contact_blocked, track.boundaries)
    ids = set()
    counts = Counter(matches=1, physical=len(physical))
    for p in physical:
        tick = p.tick
        if p.exposure in ids or track.blocked[tick]:
            raise AssertionError("Duplicate or excluded impulse")
        ids.add(p.exposure)
        counts[p.kind] += 1
        counts["between_frames"] += int(p.exposure != p.body[0])
        if direct[tick, 22]:
            counts["direct_ball"] += 1
            delta = np.linalg.norm(track.xy[tick, 22]-p.xy)
            counts["direct_beyond_4m"] += int(delta > 4.)
        if p.slot is None:
            continue
        slot = p.slot
        if (not direct[tick, 22] or not direct[tick, slot]
                or int(track.disputes[tick]) & ((1 << slot) | (1 << 22))):
            raise AssertionError("A disputed or unobserved slot acquired evidence")
        counts["linked"] += 1
        counts["linked_"+p.kind] += 1
        counts["ground_agreement"] += int(assigned[tick] == slot)
        counts["ground_unknown"] += int(assigned[tick] < 0)
        counts["ground_conflict"] += int(assigned[tick] >= 0 and assigned[tick] != slot)
    errors = []
    if challenge:
        blank = _unassigned(track)
        empty = contact_motion.detect(blank, source, view=view)
        if empty != tuple(replace(p, slot=None) for p in physical):
            raise AssertionError("Physical impulses changed with the control history")
        held, errors = _withhold(blank, source, view, physical)
        counts.update(held)
        shifted = np.roll(source.ball, 89, axis=0)
        shuffled = source.ball.reshape((-1, 5, 8, 3))[:, [3, 0, 2, 4, 1]].reshape(source.ball.shape)
        for label, ball in (("shifted", shifted), ("shuffled", shuffled)):
            altered = contact_motion.detect(track, replace(source, ball=ball))
            counts[label] = len(altered)
            counts[label+"_linked"] = sum(p.slot is not None for p in altered)
    return counts, errors, elapsed


def _sources(folder, cohort, tracks, sensors, only):
    if cohort == "fresh":
        for path in sorted((folder/tracks).glob("*.npz")):
            mid = int(path.stem)
            if mid == 1658021 or (only and mid not in only):
                continue
            sensor = folder/sensors/path.name
            track, obs = Timeline.load(path), Observations.load(sensor)
            if track.meta["match_id"] != mid or not np.array_equal(track.live, obs.live):
                raise ValueError("Mismatched fixture or eligibility mask")
            yield mid, track, obs, dict(track=checksum(path), sensor=checksum(sensor))
        return
    for mid, track, trace, proof in _archives(folder, only):
        yield mid, track, trace.peaks, proof


def _archives(folder, only=None):
    """Read the selected legacy body/ball trace and its authenticated raw peaks."""
    from .scouting.archive_motion import read
    from .scouting.run import read_archive
    from .store import connect, context

    controls = folder.parent/"attribution-20261214"
    reports = controls/"design/data/scouting-evidence"
    with closing(connect(folder/"publishing/vpg_intelligence.sqlite", read_only=True)) as db:
        for path in sorted(reports.glob("*/refresh.json")):
            mid = int(path.parent.name)
            if mid == 1658021 or (only and mid not in only):
                continue
            saved = read_archive(context(db, mid), path.parent)
            revision = saved.record["revision"]
            trace, _ = read(controls/"automatic/data", revision, saved.track, saved.data, peaks=True)
            yield mid, saved.track, trace, dict(source=revision)


def run(folder, name, tracks, sensors, cohort="both", only=None, challenge=True):
    folder = folder.resolve(strict=True)
    output = folder/name
    if not name or output.resolve().parent != folder:
        raise ValueError("Choose a new private report directory")
    output.mkdir(exist_ok=False)
    data = dict(tracks=tracks, sensors=sensors, challenge=challenge, cohorts={})
    with threadpool_limits(limits=1):
        for kind in ("fresh", "archive"):
            if cohort not in (kind, "both"):
                continue
            net = Counter()
            errors, times, records = [], [], {}
            for mid, track, source, proof in _sources(folder, kind, tracks, sensors, only):
                counts, hidden, elapsed = assess(track, source, challenge=challenge)
                net.update(counts)
                errors.extend(hidden)
                times.append(elapsed)
                records[mid] = dict(input=proof, counts=dict(counts), after_view_s=elapsed)
                print(kind, mid, dict(counts), flush=True)
            if not records or (not only and len(records) != (7 if kind == "fresh" else 17)):
                raise ValueError("Unexpected contact assessment cohort")
            data["cohorts"][kind] = dict(
                counts=dict(net), fixtures=records,
                withheld_m_p50_p95_max=(np.percentile(errors, [50, 95, 100]).tolist() if errors else []),
                after_view_s_p50_p95_max=np.percentile(times, [50, 95, 100]).tolist())
            print(kind, dict(net), flush=True)
    with (output/"result.json").open("x", encoding="utf-8") as file:
        json.dump(data, file, indent=2, allow_nan=False)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=DEFAULT)
    cli.add_argument("--name", required=True)
    cli.add_argument("--tracks", default="fresh09c")
    cli.add_argument("--sensors", default="full08")
    cli.add_argument("--cohort", choices=("both", "fresh", "archive"), default="both")
    cli.add_argument("--only", type=int, action="append")
    cli.add_argument("--no-challenge", action="store_true")
    args = cli.parse_args()
    run(args.folder, args.name, args.tracks, args.sensors, args.cohort, args.only, not args.no_challenge)
