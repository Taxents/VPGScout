"""Seal the candidate once, before emitting any review tasks.

All identifiers, roster truth, raw VOD coordinates, outcomes and forecasts
stay in the private steward file. A reviewer receives only opaque task ids.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import secrets

from siege_engine import __version__
from siege_engine.store import digest
from siege_engine.vpg.taxonomy import norm_pos_group

from .cohort import register
from .protocol import (ACTIONS, OUTCOMES, WORKSHEET_RULES, VERSION, WINDOW_MS, fields, grade, positive,
                       require, seal, sha, unique, unseal, utc)


def _forecasts(frozen, forecasts):
    """Preregistered VPG-only model and tactical candidate, both scored on the same people."""
    if forecasts is None:
        return {}
    fields(forecasts, "version", "tactical_sha", "vpg_only_sha", "trained_until_utc",
           "blind_to_test_labels", "vpg_inputs_only_for_baseline", "rows")
    plan = frozen["plan"]
    for field in ("version", "tactical_sha", "vpg_only_sha", "trained_until_utc"):
        require(forecasts[field] == plan[field], "Forecast metadata changed after registration")
    sha(forecasts["tactical_sha"])
    sha(forecasts["vpg_only_sha"])
    require(forecasts["blind_to_test_labels"] is True and forecasts["vpg_inputs_only_for_baseline"] is True,
            "Unverified forecast provenance")
    index = unique(forecasts["rows"], lambda r: (positive(r["match_id"]), positive(r["vpg_user_id"])))
    expected = {(s["match_id"], p["uid"]): p["role"] for s in frozen["selected"]
                for p in s["roster"] if p["role"]}
    require(index.keys() == expected.keys(), "Forecasts must cover each verified role, even abstentions")
    for key, row in index.items():
        fields(row, "match_id", "vpg_user_id", "role", "tactical", "vpg_only")
        require(row["role"] == expected[key], "Forecast assigned to a different role")
        grade(row["tactical"])
        grade(row["vpg_only"])
    return index


def _position_means(db, until):
    """Historical VPG position mean. Exclude duplicates, absent reports and all test grades."""
    sums, n = Counter(), Counter()
    evidence = []
    for mid, uid, position, rating in db.execute("""WITH played AS (
        SELECT p.match_id FROM player_matches p JOIN fixtures f USING(match_id)
        WHERE p.is_forfeit=0 AND f.is_forfeit=0 AND f.status='complete'
          AND f.home_team<>f.away_team AND f.home_score>=0 AND f.away_score>=0
          AND julianday(f.kickoff_utc)<julianday(?)
        GROUP BY p.match_id HAVING COUNT(*)=22 AND COUNT(DISTINCT p.vpg_user_id)=22
          AND min(p.vpg_user_id)>0
          AND SUM(p.team_slug=f.home_slug AND p.team_name=f.home_team)=11
          AND SUM(p.team_slug=f.away_slug AND p.team_name=f.away_team)=11)
        SELECT p.match_id,p.vpg_user_id,p.position,p.match_rating FROM player_matches p
        JOIN played USING(match_id) WHERE p.is_forfeit=0 AND p.match_rating BETWEEN 1 AND 10
        ORDER BY p.match_id,p.vpg_user_id""", (until,)):
        role = norm_pos_group(position)
        if role and type(rating) in (float, int):
            n[role] += 1
            sums[role] += rating
            evidence.append((mid, uid, role, rating))
    return dict(observations=dict(n), means={k: sums[k] / n[k] for k in n}, history_sha=digest(evidence))


def _no_run(db, view):
    """Keep terminal failures in the original sample, including their missed events."""
    mid = view["match_id"]
    jobs = db.execute("""SELECT id,state,spec_json FROM studio_video_jobs
        WHERE match_id=? AND source_type=? ORDER BY id""", (mid, view["source_type"])).fetchall()
    for job, state, spec in jobs:
        detail = json.loads(spec)
        # Camera rejection before local hashing cannot prove which local file
        # was attempted. The steward must leave that source unverified.
        if detail.get("vod") == view["source_key"] and detail.get("roster_sha") == view["roster_sha"]:
            if state in {"FAILED", "REJECTED_CAMERA", "REJECTED_GATE", "REVIEW"}:
                return dict(status=state, job=job, events=[])
    return dict(status="UNVERIFIED_ATTEMPT", events=[])


def _candidate(db, view, frozen, registered_at):
    mid, source = view["match_id"], view["source_key"]
    candidates = db.execute("""SELECT r.revision_sha,r.source_type,r.source_key,r.source_revision,
        r.roster_sha,r.engine_version,r.status,r.evidence_json,r.created_utc,
        a.revision_sha IS NOT NULL,r.report_key
        FROM match_video_runs r LEFT JOIN video_active a USING(match_id,revision_sha)
        WHERE r.match_id=? ORDER BY r.created_utc,r.revision_sha""", (mid,)).fetchall()
    if not candidates:
        return _no_run(db, view)
    require(len(candidates) == 1, "Multiple candidate revisions or viewpoints for a held-out fixture")
    rev, kind, key, fingerprint, roster, engine, status, evidence, created, active, report_key = candidates[0]
    require(kind == view["source_type"] and key == source and roster == view["roster_sha"],
            "Candidate recording or roster differs from registration")
    require(sha(fingerprint) not in frozen["dev_hashes"]
            and view["source_sha"] in (None, fingerprint), "Recording changed or duplicates development")
    info = json.loads(evidence)
    at = datetime.fromisoformat(created)
    if at.tzinfo is None:  # SQLite CURRENT_TIMESTAMP is UTC to seconds.
        at = at.replace(tzinfo=timezone.utc)
    require(at >= utc(registered_at).replace(microsecond=0), "Candidate predates the frozen block")
    require(engine == __version__ and info.get("algorithm") == frozen["plan"]["algorithm"]
            and info.get("diagnostics", {}).get("origin") == "presentation",
            "Wrong candidate version or legacy evidence")
    require(bool(active) == (status == "PUBLISHED"), "Stale or inconsistent publication pointer")
    result = dict(status=status, revision=sha(rev), fingerprint=fingerprint,
                  evidence_sha=digest(info), job=report_key, events=[])
    if not active:
        return result
    begin = info["start_us"]
    lengths = [round((b - a) * num * 1_000_000 / den) for a, b, num, den in db.execute(
        """SELECT start_pts,end_pts,timebase_num,timebase_den FROM vod_match_segments
            WHERE match_id=? AND source_key=? AND source_type=? AND source_sha=?""",
        (mid, source, kind, fingerprint))]
    require(len(lengths) == 1 and type(begin) is int and begin >= 0,
            "Missing or ambiguous source-time provenance")
    require(begin <= view["halves_ms"][0][0] * 1000
            and begin + lengths[0] + 1000 >= view["halves_ms"][1][1] * 1000,
            "Processed recording does not cover the registered half ranges")
    people = {r["uid"]: r for r in view["roster"]}
    participants = {uid: (side, role) for uid, side, role in db.execute(
        "SELECT vpg_user_id,side,role_code FROM video_participants WHERE match_id=? AND revision_sha=?",
        (mid, rev))}
    require(participants == {uid: ("AB".index(p["team"]), p["role"]) for uid, p in people.items()},
            "Run participants differ from frozen sides or roles")
    seen = set()
    for eid, t, action, outcome, side, actor, cue, tier in db.execute("""SELECT e.event_id,
            e.source_us,e.event_type,e.outcome,e.side,c.vpg_user_id,c.cue,c.evidence_tier
        FROM video_events e LEFT JOIN active_video_credits c ON e.event_id=c.event_id AND c.duty='actor'
        WHERE e.match_id=? AND e.revision_sha=? AND e.event_type<>'control'
        ORDER BY e.source_us,e.event_id""", (mid, rev)):
        require(eid not in seen, "Multiple actor credits for one action")
        seen.add(eid)
        require(type(t) is int and begin <= t < begin + lengths[0] + 1000, "Invalid source timestamp")
        require(action in ACTIONS and outcome in OUTCOMES, "New or unsupported event taxonomy")
        team = "AB"[side] if side is not None else None
        require(actor is None or actor in people and people[actor]["team"] == team,
                "Invalid or cross-team candidate credit")
        result["events"].append(dict(id=eid, source_us=t, action=action, outcome=outcome, team=team,
                                     actor=actor, cue=cue, tier=tier))
    return result


def code(salt, *items):
    return digest([salt, *items])[:20]


def _questions(frozen, runs, ratings, baselines, salt):
    roster, actors = {}, {}
    public, private = [], []
    public_grades, private_grades = [], []
    for view in frozen["selected"]:
        mid = view["match_id"]
        roster[mid] = {p["uid"]: p for p in view["roster"]}
        actors[mid] = {side: sorted(code(salt, "actor", mid, p["uid"]) for p in view["roster"]
                                   if p["team"] == side) for side in "AB"}
        # Every registered role has a target, regardless of prediction or recognition.
        for p in view["roster"]:
            if not p["role"]:
                continue
            uid = p["uid"]
            opaque = code(salt, "grade", mid, uid)
            public_grades.append(dict(id=opaque, role=p["role"]))
            row = ratings.get((mid, uid), {})
            private_grades.append(dict(id=opaque, match_id=mid, uid=uid, role=p["role"],
                                       league=view["league"], team=p["team"],
                                       tactical=row.get("tactical"), vpg_only=row.get("vpg_only"),
                                       position_mean=baselines["means"].get(p["role"])))
    for draw in frozen["windows"]:
        mid, start = draw["match_id"], draw["start_ms"]
        opaque = code(salt, "motion", mid, start)
        public.append(dict(id=opaque, actors=actors[mid]))
        predicted = []
        for event in runs[str(mid)]["events"]:
            relative = event["source_us"] - start * 1000
            if 0 <= relative < WINDOW_MS * 1000:
                actor = event["actor"]
                predicted.append(dict(**{k: event[k] for k in ("action", "outcome", "team", "cue", "tier")},
                                      at_ms=relative // 1000,
                                      actor=code(salt, "actor", mid, actor) if actor is not None else None))
        private.append(dict(**draw, id=opaque, predictions=predicted))
    packet = dict(version=VERSION, rules=WORKSHEET_RULES, windows=sorted(public, key=lambda x: x["id"]),
                  ratings=sorted(public_grades, key=lambda x: x["id"]))
    return packet, private, private_grades


def snapshot(db, registration, forecasts, engine_sha, *, salt=None):
    """Create or reproduce the private seal, exposing no model side channels to reviewers."""
    reg = unseal(registration, "registration")
    frozen = reg["frozen"]
    check = unseal(register(db, frozen["plan"], engine_sha, recheck=True), "registration")["frozen"]
    require(check == frozen, "Changed engine, source, lineup, fixture outcome or cohort")
    salt = sha(salt) if salt is not None else secrets.token_hex(32)
    rated = _forecasts(frozen, forecasts)
    for mid, uid in db.execute("SELECT fixture,uid FROM video_suppressed"):
        require(rated.get((mid, uid), {}).get("tactical") is None, "A withdrawn identity has a tactical forecast")
    runs = {str(v["match_id"]): _candidate(db, v, frozen, reg["created_utc"]) for v in frozen["selected"]}
    hashes = [run["fingerprint"] for run in runs.values() if "fingerprint" in run]
    require(len(set(hashes)) == len(hashes), "Cross-fixture duplicate candidate recording")
    baselines = _position_means(db, frozen["plan"]["trained_until_utc"])
    packet, windows, ratings = _questions(frozen, runs, rated, baselines, salt)
    payload = dict(registration=registration, forecasts=forecasts, salt=salt, packet_sha=digest(packet),
                   candidates=runs, windows=windows, ratings=ratings, position_mean=baselines)
    return seal("key", payload), packet


def verify(db, key, engine_sha):
    """Rebuild the snapshot to detect a later withdrawal, revised run or altered key."""
    data = unseal(key, "key")
    replay, packet = snapshot(db, data["registration"], data["forecasts"], engine_sha, salt=data["salt"])
    require(replay == key, "Changed model, source, roster, withdrawal, baseline or predictions")
    return data, packet


def steward(data):
    """Media list for a separate, trusted human preparing the blinded original motion."""
    views = {v["match_id"]: v for v in data["registration"]["payload"]["frozen"]["selected"]}
    tasks = []
    for w in data["windows"]:
        mid, start = w["match_id"], w["start_ms"]
        view = views[mid]
        tasks.append(dict(id=w["id"], match_id=mid, source_key=view["source_key"],
                          start_ms=start, end_ms=start + WINDOW_MS,
                          actors=[dict(id=code(data["salt"], "actor", mid, p["uid"]),
                                       uid=p["uid"], team=p["team"]) for p in view["roster"]]))
    grades = []
    for r in data["ratings"]:
        view = views[r["match_id"]]
        grades.append(dict(id=r["id"], match_id=r["match_id"], uid=r["uid"], role=r["role"],
                           source_key=view["source_key"], halves_ms=view["halves_ms"]))
    return dict(version=VERSION, packet_sha=data["packet_sha"], windows=tasks, ratings=grades)
