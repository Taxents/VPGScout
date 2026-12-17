"""Admission checks for the unattended scouting queue.

These are coverage floors for publishing *provisional* examples. They never
certify the accuracy of the identities or of any individual action.
"""
import json

from .recovery_benchmark import read
from .recovery_engine import decide
from .scout_evidence import tracking_quality
from .scouting_observation import MatchClock


class Withheld(ValueError):
    """Continue with a different recording instead of publishing this one."""


def full_clock(coverage, n):
    if (coverage.get("clock_reset") or coverage.get("clock_complete") is not True
            or not coverage.get("clock_timeline")):
        raise Withheld("Incomplete match clock")
    anchors = MatchClock(coverage["clock_timeline"], n).anchors
    if len(anchors) < 60 or anchors[0][1] > 120 or anchors[-1][1] < 5400:
        raise Withheld("Missing kickoff or full-time clock")
    # Two distinct timestamps per 15-minute interval. Neither a late score
    # nor repeats of a paused screen can establish the intervening game.
    bins = [set() for _ in range(6)]
    for _, sec in anchors:
        if 0 <= sec < 5400:
            bins[sec//900].add(sec)
    if min(map(len, bins)) < 2:
        raise Withheld("Missing match period")
    return [anchors[0][1], anchors[-1][1]]


def supported(q):
    live = q["live"]
    if live < 3600:
        raise Withheld("Too little active play")
    if q["complete"]*5 < live*4:
        raise Withheld("Insufficient simultaneous support")
    if q["player_direct"]*10 < live*22*7 or q["ball_direct"]*2 < live:
        raise Withheld("Too few direct measurements")


def inspect(target, spec):
    """Recompute the admission metrics from the candidate before publication."""
    from .scouting_intake import solver_version, check
    from .state_motion import measure
    path = target/"evaluation.json"
    if not path.is_file():
        raise Withheld("Second pass did not improve safely")
    data, revision = read(target)
    evaluation = json.loads(path.read_bytes())
    version = solver_version()
    proof = data.get("scouting_provenance") or {}
    if (target.name != revision or evaluation.get("solver") != version or proof.get("solver") != version
            or evaluation.get("decision") != "accepted" or decide(evaluation) != "accepted"):
        raise Withheld("Tracking did not pass the stability comparison")
    source = data["source_screen"]
    frames = data["frames"]
    if (data["id"] != spec["mid"] or data["vod"] != spec["vod"] or data["start"] != spec["start"]
            or data["fps"] != 6 or not data.get("persistent_slots")
            or any(source.get(k) != v for k, v in spec.items())):
        raise Withheld("Source registration changed")
    check(spec, source["coverage"], len(frames))
    clock = full_clock(source["coverage"], len(frames))
    q = tracking_quality(frames)
    supported(q)
    motion = measure(frames)
    stats = evaluation["final"]
    if (any(stats[k] != q[k] for k in ("live", "players", "ball", "complete"))
            or motion != stats["motion"] or motion["player_jumps"] or motion["ball_jumps"]):
        raise Withheld("Tracking audit failed")
    return dict(revision=revision, clock=clock, quality=q, motion=motion)
