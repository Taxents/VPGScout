"""Challenge observed opposing changes without events, accounts or match totals.

Use every consecutive pair of opposite grounded slots within 0.91 seconds.
This denominator includes fly-bys and ambiguous encounters outside possession
spells. A fast free segment can contradict a tackle. It never credits a pass.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from .benchmark_contact_feet import _adversaries, _blank, _cohorts
from .benchmark_tracking import DEFAULT
from .scouting import contact, contact_motion, exchange, goal_motion


def _adjacent(track):
    owners, _ = contact.grounded(track, track.direct, track.contact_blocked, track.boundaries)
    at = np.flatnonzero(owners >= 0)
    first, last = at[:-1], at[1:]
    seconds = track.time
    eligible = (owners[first]//11 != owners[last]//11) & (seconds[last]-seconds[first] <= .91)
    return [(int(a), int(b), int(owners[a]), int(owners[b]))
            for a, b in zip(first[eligible], last[eligible], strict=True)]


def _verify(source, view, change):
    """Check that the audit actually addresses measured bodies and ball peaks."""
    rows = list(change.references)
    for q, k, _, ray in change.boots:
        bodies = contact_motion.exposure_feet(source, q, view.legacy)
        if bodies is None or bodies[k, 3] < .53:
            raise AssertionError("Missing or weak boot in change audit")
        rows.append((q, ray))
    for q, k, j, ray in change.challenge:
        bodies = contact_motion.exposure_feet(source, q, view.legacy)
        if bodies is None or j == k or np.any(bodies[[k, j], 3] < .53):
            raise AssertionError("A challenge needs two distinct simultaneous feet")
        rows.append((q, ray))
    if change.pivot >= 0 and change.pivot not in dict(change.references):
        raise AssertionError("Motion response is missing from audit")
    q, ray = np.asarray(rows).T
    if (np.any(source.ball[q, ray, 2] <= 0.) or not np.isfinite(view.times[q]).all()
            or np.any(view.group[q] != view.group[q[0]])):
        raise AssertionError("Missing or cross-shot positive evidence")
    if change.kind == "exchange" and (not change.challenge or change.conflicts):
        raise AssertionError("Unwitnessed or conflicting exchange")


def _counts(values):
    counts = Counter(cases=0)
    for hit in values:
        counts["cases"] += 1
        counts[hit.kind if hit is not None else "unknown"] += 1
    return counts


def _held(track, source, trace, view, actual):
    """Remove an interior non-body, non-centre measurement and repeat the query."""
    masked = source.ball.copy()
    hidden = []
    for pair, hit in actual.items():
        choices = [(q, j) for q, j in hit.references[1:-1] if q%2 and q%5 != 2]
        if choices:
            q, ray = choices[len(choices)//2]
            masked[q] = 0.
            hidden.append((pair, hit.code, q, ray))
    counts, errors = Counter(hidden=len(hidden)), []
    if not hidden:
        return counts, errors
    # The geometry challenge removes previous owner and event decisions.
    probe = exchange.assess(track, replace(source, ball=masked), _blank(trace))
    for pair, code, q, ray in hidden:
        found = probe.between(*pair)
        if found is None:
            continue
        stamps, rays = np.asarray(found.references).T
        if q in stamps or any(row[0] == q for row in found.boots+found.challenge):
            raise AssertionError("Reused a hidden ball ray")
        counts["recovered"] += 1
        if found.code != code:
            counts["changed"] += 1
            continue
        right = int(np.searchsorted(stamps, q))
        if not 0 < right < len(stamps):
            continue
        lo, hi = stamps[right-1:right+1]
        if hi-lo > 4:
            continue
        u = (view.times[q]-view.times[lo])/(view.times[hi]-view.times[lo])
        guess = (1.-u)*view.floor[lo, rays[right-1]]+u*view.floor[hi, rays[right]]
        error = float(np.linalg.norm(guess-view.floor[q, ray]))
        errors.append(error)
        counts["interior"] += 1
        counts["within_80cm"] += int(error < .8)
    return counts, errors


def assess(track, source, trace=None, *, challenge=True):
    queries = _adjacent(track)
    view = goal_motion._view(track, source)
    if trace is None:
        if view.legacy:
            raise ValueError("An authenticated archive trace is required")
        trace = contact.trace(track, source, view=view)
    pivots = contact_motion.detect(track, source, view=view, trace=trace)
    segments = contact_motion.transitions(track, source, trace, view=view, pivots=pivots)
    start = time.perf_counter()
    probe = exchange.assess(track, source, trace, view=view, pivots=pivots, intervals=segments)
    actual = {pair: probe.between(*pair) for pair in queries}
    seconds = time.perf_counter()-start
    counts = _counts(actual.values())
    counts.update(matches=1, live=int(track.live.sum()))
    accepted = {pair: hit for pair, hit in actual.items() if hit is not None}
    for change in accepted.values():
        _verify(source, view, change)
    audits = [hit.audit() for hit in accepted.values()]
    controls, errors = {}, []
    if challenge:
        hidden, errors = _held(track, source, trace, view, accepted)
        counts.update(hidden)
        # Withholding prior vetoes lets any new false correspondence surface.
        for label, obs in _adversaries(source, view.legacy):
            trial = exchange.assess(track, obs, _blank(trace))
            controls[label] = _counts(trial.between(*pair) for pair in queries)
    return counts, audits, controls, errors, seconds


def run(folder, name, *, manifest=None, archive=False, challenge=True):
    folder = folder.resolve(strict=True)
    out = folder/name
    if not name or out.resolve().parent != folder or not (archive or manifest):
        raise ValueError("Choose checksum-bound input and a new private report name")
    out.mkdir(exist_ok=False)
    totals, controls = defaultdict(Counter), defaultdict(lambda: defaultdict(Counter))
    errors, timing, fixtures = defaultdict(list), defaultdict(list), defaultdict(dict)
    with threadpool_limits(limits=1):
        for group, mid, track, source, trace, proof in _cohorts(folder, manifest, archive):
            metrics, evidence, null, err, sec = assess(track, source, trace, challenge=challenge)
            totals[group].update(metrics)
            errors[group].extend(err)
            timing[group].append(sec)
            for label, values in null.items():
                controls[group][label].update(values)
            fixtures[group][mid] = dict(input=proof, counts=metrics, evidence=evidence, controls=null,
                                        after_contacts_s=sec)
            print(group, mid, dict(metrics), flush=True)
    if archive and len(fixtures["archive"]) != 17:
        raise ValueError("Incomplete archive contact cohort")
    output = dict(challenge=challenge, cohorts={})
    for group in totals:
        output["cohorts"][group] = dict(
            counts=totals[group], controls=controls[group], fixtures=fixtures[group],
            after_contacts_s_p50_p95_max=np.percentile(timing[group], [50, 95, 100]).tolist(),
            hidden_ball_m_p50_p95_max=(np.percentile(errors[group], [50, 95, 100]).tolist()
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
