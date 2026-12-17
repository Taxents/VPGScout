"""Verify live scouting reports against accepted tracking, with cut-aware gap counts.

This is an offline audit. It does not import video, select revisions or publish data.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path

from .recovery_benchmark import read, report, series
from .recovery_phases import breakdown
from .scout_evidence import tracking_quality
from .scouting_audit import DB, reader
from .scouting_intake import solver_version
from .scouting_integrity import reconcile
from .scouting_report_cache import active_sources
from .state_motion import measure


def interruptions(frames, *, open_only=False):
    """Count contiguous unsupported time even as the missing player or sensor changes."""
    spans = []
    current = None
    for tick, f in enumerate(frames):
        if not f["live"] or open_only and f.get("review_phase", "open") != "open":
            current = None
            continue
        players = sum(p[3] == 7 for side in ("team", "other") for p in f[side])
        ball = f["ball"][2] == 7
        if not (players or ball):
            current = None
            continue
        if current is None or f.get("cut"):
            current = dict(start=tick, end=tick, samples=0, ball_only=0, players_only=0,
                           both=0, peak_missing_players=0, no_projection=0)
            spans.append(current)
        current["end"] = tick + 1
        current["samples"] += 1
        current["both" if players and ball else "ball_only" if ball else "players_only"] += 1
        current["peak_missing_players"] = max(current["peak_missing_players"], players)
        current["no_projection"] += int(not f.get("camera_pose"))
    totals = Counter(dict.fromkeys(("ball_only", "players_only", "both", "no_projection", "samples"), 0))
    for span in spans:
        for k in ("ball_only", "players_only", "both", "no_projection", "samples"):
            totals[k] += span[k]
    return dict(count=len(spans), at_least_one_second=sum(s["samples"] >= 6 for s in spans),
                **totals, longest=sorted(spans, key=lambda s: -s["samples"])[:5])


def screen(doc):
    """Check role evidence and review-only attribution separately from coverage."""
    t = doc["tactics"]
    people = {row["uid"] for row in doc["players"]}
    if len(people) != 22 or len(doc["players"]) != 22 or t["publication"] is not False:
        raise ValueError("unexpected lineup size or publication state")
    for p in doc["players"]:
        if p.get("reported") is False and any(
                p.get(k) is not None for k in ("rating", "passes", "tackles", "saves", "shots", "goals", "assists")):
            raise ValueError("unreported appearance exposes a grade or action total")
        if p.get("grade_only") and (not p["reported"] or any(
                p[k] is not None for k in ("passes", "tackles", "saves", "shots", "goals", "assists"))):
            raise ValueError("grade-only appearance exposes an action total")
    linked = Counter()
    goals = []
    for i, note in enumerate(t["moments"]):
        if i != note["id"] or not 0 <= note["start"] <= note["at"] < note["end"] <= len(doc["frames"]):
            raise ValueError("invalid moment reference or source time")
        if actor := note.get("person"):
            if actor["uid"] not in people or note["kind"] == "finish":
                raise ValueError("invalid actor or scorer attribution")
            linked[str(actor["uid"])] += 1
        if note["kind"] == "finish":
            goals.append(note["at"])
    if sorted(goals) != sorted(f["at"] for f in t["finishes"]) or len(set(goals)) != len(goals):
        raise ValueError("duplicate or mislinked score change")
    if set(linked) != set(t["profiles"]):
        raise ValueError("actor and profile indexes differ")
    actions = 0
    for uid, profile in t["profiles"].items():
        n = profile["counts"]
        if not (n["controls"] + n["support"] + n["defence"] == n["observed"] <= linked[uid]
                and n["controls"] == n["teammate"] + n["opponent"] + n["unclear"]):
            raise ValueError("double counted or incomplete profile")
        actions += n["observed"]
    return dict(lineup=len(people), moments=len(t["moments"]), possible_links=sum(linked.values()),
                linked_appearances=len(linked), distinct_examples=actions,
                score_windows=len(goals), fixture_goals=doc["match"]["home_score"] + doc["match"]["away_score"])


def check_fixture(conn, doc):
    mid = doc["id"]
    fields = ("home_team", "away_team", "home_score", "away_score")
    match = conn.execute("""SELECT home_team,away_team,home_score,away_score FROM fixtures
                           WHERE match_id=? AND status='complete' AND is_forfeit=0""", (mid,)).fetchone()
    if not match or tuple(match) != tuple(doc["match"][k] for k in fields):
        raise ValueError(f"{mid} teams or score mismatch")
    lineup = Counter(tuple(row) for row in conn.execute(
        "SELECT vpg_user_id,team_name,position FROM player_matches WHERE match_id=?", (mid,)))
    if lineup != Counter((p["uid"], p["club"], p["position"]) for p in doc["players"]):
        raise ValueError(f"{mid} player, club or role mismatch")


def inspect(database, source, version, conn):
    data, revision = read(source)
    fixture = data["id"]
    result = json.loads((source / "evaluation.json").read_bytes())
    if result["decision"] != "accepted" or result["solver"] != version:
        raise ValueError(f"{fixture} is not accepted under this solver")
    doc = report(database, fixture, revision)
    check_fixture(conn, doc)
    frames = data["frames"]
    series(frames)
    quality = tracking_quality(frames)
    phases = breakdown(frames)
    motion = measure(frames)
    if (doc["quality"] != quality or tracking_quality(doc["frames"]) != quality
            or phases != result["profile"] or motion != result["final"]["motion"]
            or any(quality[k] != result["final"][k] for k in ("live", "players", "ball", "complete"))):
        raise ValueError(f"{fixture} report disagrees with tracking")
    if motion["player_jumps"] or motion["ball_jumps"]:
        raise ValueError(f"{fixture} exceeds the motion limits")
    stats = screen(doc)
    stats.update(reconcile(database, data, doc))
    gaps = interruptions(frames)
    open_gaps = interruptions(frames, open_only=True)
    live = phases.get("open", {})
    if (gaps.get("samples", 0) != quality["live"] - quality["complete"]
            or open_gaps.get("samples", 0) != live.get("samples", 0) - live.get("complete", 0)):
        raise ValueError(f"{fixture} gaps do not reconcile")
    return dict(fixture=fixture, revision=revision, vod=data["vod"], start=data["start"],
                quality=quality, phases=phases, motion=motion, report=stats,
                gaps=gaps, open_gaps=open_gaps)


def audit(database, expected=None):
    version = solver_version()
    sources = active_sources(database)
    if not sources or expected is not None and len(sources) != expected:
        raise ValueError("unexpected number of active reports")
    with closing(reader(database)) as conn:
        conn.execute("BEGIN")
        records = [inspect(database, path, version, conn) for path in sources]
    if sources != active_sources(database):
        raise ValueError("the active reports changed during verification")
    totals = defaultdict(Counter)
    phases = defaultdict(Counter)
    for row in records:
        for k in ("quality", "motion", "report", "gaps", "open_gaps"):
            totals[k].update({a: b for a, b in row[k].items() if a != "longest"})
        for phase, counts in row["phases"].items():
            phases[phase].update(counts)
    return dict(solver=version, hz=6, totals=dict(totals), phases=dict(phases), fixtures=records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=DB)
    cli.add_argument("--expect", type=int)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = audit(args.db, args.expect)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result["totals"], indent=2))
    print("Open play", dict(result["phases"].get("open", {})))
