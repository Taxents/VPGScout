"""Independent survey comparison and adjudication, without access to the private key."""
from __future__ import annotations

from collections import Counter
import statistics

from .protocol import RULES, TOLERANCE_MS, require, validate_review


def pair(pred, truth):
    """Time-only assignment within each action.

    For absolute time error there is always a noncrossing optimum. Match as
    many timestamps as possible and minimize total error in that order. The
    stable tie break never inspects side, actor, outcome, cue or confidence.
    """
    pairs = []
    kinds = {x["action"] for x in pred} & {x["action"] for x in truth}
    for action in sorted(kinds):
        a = sorted((e["at_ms"], i) for i, e in enumerate(pred) if e["action"] == action)
        b = sorted((e["at_ms"], j) for j, e in enumerate(truth) if e["action"] == action)
        best = [[(0, 0) for _ in range(len(b) + 1)] for _ in range(len(a) + 1)]
        step = {}
        for i, (t, _) in enumerate(a, 1):
            for j, (u, _) in enumerate(b, 1):
                choices = [(best[i - 1][j], 0), (best[i][j - 1], 1)]
                if abs(t - u) <= TOLERANCE_MS:
                    count, cost = best[i - 1][j - 1]
                    choices.append(((count + 1, cost - abs(t - u)), 2))
                best[i][j], step[i, j] = max(choices)
        i, j = len(a), len(b)
        while i and j:
            direction = step[i, j]
            if direction == 2:
                pairs.append((a[i - 1][1], b[j - 1][1]))
            i -= direction != 1
            j -= direction != 0
    return sorted(pairs)


def _events(first, second, stats):
    left, right = first["events"], second["events"]
    pairs = pair(left, right)
    stats.update(windows=1, first_events=len(left), second_events=len(right), time_pairs=len(pairs))
    agree = (first["hidden_ms"] == second["hidden_ms"] and len(pairs) == len(left) == len(right))
    events = []
    for i, j in pairs:
        a, b = left[i], right[j]
        for k in ("team", "actor", "outcome", "difficulty"):
            if a[k] == b[k]:
                stats[f"same_{k}"] += 1
            else:
                agree = False
        events.append({**a, "at_ms": (a["at_ms"] + b["at_ms"]) // 2})
    if not agree:
        stats["window_disagreements"] += 1
        return None
    return {**first, "events": events}


def resolve(packet, first, second, third=None):
    """Do not show either earlier answer to the adjudicator or silently drop disputes."""
    one, w1, r1 = validate_review(packet, first)
    two, w2, r2 = validate_review(packet, second)
    require(one != two, "Two distinct independent reviewers are required")
    stats = Counter()
    wins, grades, delta = {}, {}, []
    for key in w1:
        result = _events(w1[key], w2[key], stats)
        if result is not None:
            wins[key] = result
    for key in r1:
        a, b = r1[key]["grade"], r2[key]["grade"]
        if a is None or b is None:
            if a == b:
                grades[key] = None
                stats["both_grades_unavailable"] += 1
                continue
        else:
            delta.append(abs(a - b))
            if abs(a - b) <= RULES["rating_tolerance"]:
                grades[key] = (a + b) / 2
                continue
        stats["grade_disagreements"] += 1
    dispute = {**packet, "adjudication": True,
               "windows": [w for w in packet["windows"] if w["id"] not in wins],
               "ratings": [r for r in packet["ratings"] if r["id"] not in grades]}
    pending = bool(dispute["windows"] or dispute["ratings"])
    if third is not None:
        require(pending, "No disagreements require adjudication")
        arbiter, w3, r3 = validate_review(dispute, third)
        require(arbiter not in (one, two), "Adjudication requires a third independent reviewer")
        wins.update(w3)
        grades.update({k: r["grade"] for k, r in r3.items()})
        pending = False
    agreement = dict(stats, matched_grades=len(delta),
                     grade_mae=statistics.fmean(delta) if delta else None,
                     adjudicated=bool(third), reviewers=3 if third is not None else 2)
    return dict(pending=dispute if pending else None, windows=wins, grades=grades, agreement=agreement)
