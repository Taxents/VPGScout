"""Frozen scoring rules and strict interchange for independent 11v11 evaluation."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import math
import re

from siege_engine.store import canonical, digest

VERSION = "siege-blind-v3.2"
CUTOFF = datetime(2026, 12, 15, tzinfo=timezone.utc)
WINDOW_MS = 20_000
TOLERANCE_MS = 500
MIN_WINDOWS = 200
# A reserve for obscured footage is sampled before anyone sees model output.
# All draws are retained. The final score does not stop at the first 200.
MAX_WINDOWS = 240
MAX_PER_HALF = 10
TEAM_PRECISION = .95
TEAM_RECALL = .80
NAMED_PRECISION = .98
ACTIONS = {
    "pass": "Release towards a teammate, including an outlet. Success on controlled reception.",
    "shot": "Attempt to score, including headers. Success only for a goal.",
    "goal": "Score change with no observable shot attempt. Never duplicate a scoring shot.",
    "clearance": "Release to clear danger without an intended teammate. Mark observed.",
    "duel": "Start of a direct challenge. Label the primary defender and whether they stop the attacker.",
    "won": "First controlled possession after a recovery or interception. Label the winner.",
    "lost": "Release or dispossession that gives the other team control. Label the losing player.",
    "block": "First contact preventing a shot from reaching goal. Label the blocker.",
    "save": "Keeper prevents a shot from scoring. Label the keeper at first contact.",
    "claim": "Keeper secures an incoming cross. Label the keeper at first contact.",
    "catch": "Keeper holds an unclassified delivery. Mark observed only when neither a shot nor a cross can be verified.",
    "sweep": "Keeper collects or cuts out play beyond their area. Label the keeper.",
    "run": "Start of a run in behind without an assigned marker. Mark observed.",
    "tracked": "Start of a run with a primary marker. Label the defender and whether they contain the run.",
}
OUTCOMES = ("success", "failure", "observed", "unresolved")
DIFFICULTY = ("clear", "crowded", "airborne", "obstructed", "uncertain")
ATTEST = (
    "human_reviewer", "original_full_motion", "independent_review",
    "blind_to_model_and_other_reviews", "grade_identity_and_score_hidden",
)
RULES = dict(version=VERSION, earliest_fixture_utc=CUTOFF.isoformat(), window_ms=WINDOW_MS,
             tolerance_ms=TOLERANCE_MS, min_continuous_windows=MIN_WINDOWS,
             max_draws=MAX_WINDOWS, maximum_per_half=MAX_PER_HALF, team_precision=TEAM_PRECISION,
             team_recall=TEAM_RECALL, named_precision=NAMED_PRECISION, actions=ACTIONS,
             outcomes=list(OUTCOMES), difficulty=list(DIFFICULTY),
             rating_target="Independent blinded full-match role grade from 1 to 10",
             rating_metric="Strictly lower paired MAE than VPG-only and position mean",
             pairing="Within type, maximum matches then minimum absolute source-time error",
             rating_tolerance=0.5)
RULE_HASH = digest(RULES)
# Reviewers need the task definition. Keep the candidate's targets, timing
# allowance, baseline choices and acceptance thresholds out of the worksheet.
WORKSHEET_RULES = {k: RULES[k] for k in ("window_ms", "actions", "outcomes", "difficulty")}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, *names):
    require(type(obj) is dict and obj.keys() == set(names),
            f"Expected exactly these fields: {', '.join(names)}")


def token(value):
    require(type(value) is str and 0 < len(value) <= 128 and value == value.strip()
            and all(c.isprintable() for c in value), "Missing or invalid identifier")
    return value


def sha(value):
    require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value), "SHA-256 required")
    return value


def positive(value):
    require(type(value) is int and value > 0, "Positive integer required")
    return value


def utc(value):
    moment = datetime.fromisoformat(token(value))
    require(moment.tzinfo is not None, "Every time requires an explicit UTC offset")
    return moment.astimezone(timezone.utc)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def grade(value):
    require(value is None or (type(value) in (float, int) and math.isfinite(value) and 1 <= value <= 10),
            "Grade must be a finite 1–10 value or null")
    return value


def sequence(collection):
    require(type(collection) is list, "Expected a list")
    return collection


def unique(items, key):
    result = {}
    for item in sequence(items):
        name = key(item)
        require(name not in result, "Duplicate entry")
        result[name] = item
    return result


def _pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, "Duplicate JSON object key")
        result[key] = value
    return result


def read(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs)
    require(type(value) is dict, "Expected a JSON object")
    canonical(value)  # Reject NaN and overflowed numeric literals everywhere.
    return value


def save(path, doc):
    data = json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2, sort_keys=True)
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data + "\n")


def seal(stage, payload):
    body = dict(protocol=RULE_HASH, stage=stage, payload=payload)
    return dict(**body, sha256=digest(body))


def unseal(doc, stage):
    fields(doc, "protocol", "stage", "payload", "sha256")
    require(doc == seal(stage, doc["payload"]), "Wrong stage, altered data or changed protocol")
    return doc["payload"]


def blank(packet):
    """An unanswered prompt is distinct from an explicitly surveyed event-free window."""
    return dict(version=VERSION, packet_sha=digest(packet), reviewer="",
                attestations={k: False for k in ATTEST},
                windows=[dict(id=w["id"], surveyed=False, hidden_ms=[], events=[])
                         for w in packet["windows"]],
                ratings=[dict(id=g["id"], surveyed=False, grade=None, unavailable_reason="")
                         for g in packet["ratings"]])


def _review_event(event, roster, hidden):
    fields(event, "at_ms", "action", "team", "actor", "outcome", "difficulty")
    at = event["at_ms"]
    require(type(at) is int and 0 <= at < WINDOW_MS, "Event outside the scored window")
    require(not any(a <= at < b for a, b in hidden), "Event in an unobservable interval")
    require(token(event["action"]) in ACTIONS and event["outcome"] in OUTCOMES
            and event["difficulty"] in DIFFICULTY, "Unknown action, outcome or difficulty")
    team = event["team"]
    require(team in (None, "A", "B"), "Invalid team")
    actor = event["actor"]
    if actor is not None:
        require(team and token(actor) in roster[team], "Actor outside the verified side or roster")
    if event["action"] in {"run", "clearance"}:
        require(event["outcome"] in {"observed", "unresolved"}, "Invalid observation outcome")
    else:
        require(event["outcome"] != "observed", "Use a resolved outcome or unresolved")


def validate_review(packet, reply):
    """Validate a complete review independently of all model output."""
    fields(reply, "version", "packet_sha", "reviewer", "attestations", "windows", "ratings")
    require(reply["version"] == VERSION and reply["packet_sha"] == digest(packet),
            "Review belongs to another packet")
    reviewer = token(reply["reviewer"]).casefold()
    fields(reply["attestations"], *ATTEST)
    require(all(v is True for v in reply["attestations"].values()), "Missing reviewer attestations")
    windows = unique(reply["windows"], lambda w: token(w["id"]))
    ratings = unique(reply["ratings"], lambda r: token(r["id"]))
    require(set(windows) == {w["id"] for w in packet["windows"]}
            and set(ratings) == {r["id"] for r in packet["ratings"]}, "Incomplete or unknown tasks")
    for question in packet["windows"]:
        row = windows[question["id"]]
        fields(row, "id", "surveyed", "hidden_ms", "events")
        require(row["surveyed"] is True, "Explicitly survey every window, including empty windows")
        end = 0
        for interval in sequence(row["hidden_ms"]):
            require(type(interval) is list and len(interval) == 2, "Expected [start_ms,end_ms]")
            a, b = interval
            require(type(a) is int and type(b) is int and end <= a < b <= WINDOW_MS,
                    "Unobservable intervals must be sorted, disjoint and inside the window")
            end = b
        for event in sequence(row["events"]):
            _review_event(event, question["actors"], row["hidden_ms"])
        # Exact same actor, event and instant cannot be annotated twice.
        unique(row["events"], lambda e: (e["action"], e["at_ms"], e["team"], e["actor"]))
    for row in ratings.values():
        fields(row, "id", "surveyed", "grade", "unavailable_reason")
        require(row["surveyed"] is True, "Explicitly review every rating target")
        if grade(row["grade"]) is None:
            token(row["unavailable_reason"])
        else:
            require(row["unavailable_reason"] == "", "Contradictory rating and unavailability")
    return reviewer, windows, ratings
