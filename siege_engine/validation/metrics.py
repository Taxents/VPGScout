"""Scoring for a sealed batch. Never publish to a ratings table from this module."""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
import math
import random
import statistics

from .protocol import (MIN_WINDOWS, NAMED_PRECISION, TEAM_PRECISION, TEAM_RECALL,
                       TOLERANCE_MS, VERSION, WINDOW_MS, require)
from .reviews import pair
from .snapshot import code

RATES = {
    "event_precision": ("paired", "predicted"),
    "event_recall": ("paired", "truth"),
    "team_precision": ("team_correct", "predicted"),
    "team_recall": ("team_correct", "team_known"),
    "named_precision": ("team_actor_correct", "named_predictions"),
    "named_coverage": ("named_on_identifiable", "identifiable"),
    "named_recall": ("team_actor_correct", "identifiable"),
    "outcome_accuracy": ("outcome_correct", "outcome_known"),
    "joint_recall": ("joint_correct", "all_known"),
}
GATES = dict(team_precision=TEAM_PRECISION, team_recall=TEAM_RECALL, named_precision=NAMED_PRECISION)


def fraction(k, n):
    return k / n if n else None


def _rates(counts):
    return {name: fraction(counts[a], counts[b]) for name, (a, b) in RATES.items()}


@lru_cache(maxsize=256)
def _exact(k, n):
    if not n:
        return None
    if not k:
        return 0.
    # This one-sided 95% bound assumes independent trials. Also report
    # whole-fixture and whole-club uncertainty for repeated observations.
    from scipy.special import betaincinv
    return float(betaincinv(k, n - k + 1, .05))


def _quantile(values, q):
    return sorted(values)[math.ceil(len(values) * q) - 1] if values else None


def _parts(pred, truth):
    """Emit one row per match, false positive or false negative. No identity-based rematching."""
    pairs = dict(pair(pred, truth))
    linked = set(pairs.values())
    for i, p in enumerate(pred):
        t = truth[pairs[i]] if i in pairs else None
        duplicate = t is None and any(x["action"] == p["action"]
                                      and abs(p["at_ms"] - x["at_ms"]) <= TOLERANCE_MS for x in truth)
        yield p, t, duplicate
    for j, t in enumerate(truth):
        if j not in linked:
            yield None, t, False


def counts_for(p, t, duplicate=False):
    c = Counter()
    if p is not None:
        c["predicted"] += 1
        c["named_predictions" if p["actor"] is not None else "actor_abstentions"] += 1
        c["team_abstentions"] += p["team"] is None
        c["outcome_abstentions"] += p["outcome"] == "unresolved"
    if t is not None:
        c["truth"] += 1
        c["team_known"] += t["team"] is not None
        c["identifiable"] += t["actor"] is not None
        c["outcome_known"] += t["outcome"] != "unresolved"
        c["all_known"] += t["actor"] is not None and t["outcome"] != "unresolved"
    if p is None:
        c["missed"] += 1
    elif t is None:
        c["extra"] += 1
        c["duplicates"] += duplicate
    else:
        c["paired"] += 1
        team = t["team"] is not None and p["team"] == t["team"]
        actor = t["actor"] is not None and p["actor"] == t["actor"]
        outcome = t["outcome"] != "unresolved" and p["outcome"] == t["outcome"]
        c["team_correct"] += team
        c["actor_correct"] += actor
        c["team_actor_correct"] += team and actor
        c["outcome_correct"] += outcome
        c["team_outcome_correct"] += team and outcome
        c["joint_correct"] += team and actor and outcome
        c["named_on_identifiable"] += p["actor"] is not None and t["actor"] is not None
        # A known opposing team rules the claimed player out. When the
        # reviewer cannot see either team or player the claim is still
        # unverified and belongs only to the optimistic sensitivity bound.
        c["named_unverifiable"] += (p["actor"] is not None and p["team"] is not None
                                    and t["actor"] is None and (team or t["team"] is None))
        c["team_unverifiable"] += p["team"] is not None and t["team"] is None
        c["wrong_side"] += t["team"] is not None and p["team"] is not None and not team
        c["wrong_name"] += t["actor"] is not None and p["actor"] is not None and not actor
    return c


def _visible(predicted, review, total):
    """A pairing may not cross even a short unobservable interval."""
    total["surveyed_windows"] += 1
    total["continuous_windows"] += not review["hidden_ms"]
    begin = 0
    for end, resume in [*review["hidden_ms"], (WINDOW_MS, WINDOW_MS)]:
        total["visible_ms"] += end - begin
        total["hidden_ms"] += resume - end
        total["predictions_in_hidden_intervals"] += sum(end <= p["at_ms"] < resume for p in predicted)
        pred = [e for e in predicted if begin <= e["at_ms"] < end]
        truth = [e for e in review["events"] if begin <= e["at_ms"] < end]
        yield from _parts(pred, truth)
        begin = resume


def _bootstrap(groups, statistic, *, upper=False):
    """Resample entire blocks, never individual events or repeated source frames."""
    blocks = list(groups.values())
    if len(blocks) < 2:
        return None
    rng = random.Random(2703)
    values = []
    for _ in range(2_000):
        sample = rng.choices(blocks, k=len(blocks))
        value = statistic(sample)
        if value is not None:
            values.append(value)
    if len(values) < 1900:
        return None
    return _quantile(values, .95 if upper else .05)


def _cluster_ratio(groups, numerator, denominator):
    return _bootstrap(groups, lambda rows: fraction(sum(c[numerator] for c in rows),
                                                    sum(c[denominator] for c in rows)))


def _cluster_add(blocks, view, counts):
    blocks["fixture"][view["match_id"]].update(counts)
    # Whole matches are credited to both club clusters. Each match therefore
    # has the same total weight even when clubs appear different numbers of times.
    for club in view["clubs"]:
        blocks["club"][club].update(counts)


def _blocks():
    return dict(fixture=defaultdict(Counter), club=defaultdict(Counter))


def events(data, reviews, sample="rate"):
    frozen = data["registration"]["payload"]["frozen"]
    views = {v["match_id"]: v for v in frozen["selected"]}
    roles = {code(data["salt"], "actor", mid, p["uid"]): p["role"] for mid, v in views.items()
             for p in v["roster"]}
    overall, timing = Counter(), []
    slices = defaultdict(lambda: defaultdict(Counter))
    clusters = _blocks()
    for window in data["windows"]:
        if window["sample"] != sample:
            continue
        mid = window["match_id"]
        view = views[mid]
        local = Counter()
        for p, t, dup in _visible(window["predictions"], reviews[window["id"]], local):
            c = counts_for(p, t, dup)
            if p is not None and t is not None:
                timing.append(abs(p["at_ms"] - t["at_ms"]))
            local.update(c)
            event = t if t is not None else p
            dimensions = dict(action=event["action"], team=event["team"],
                              role=roles.get(event["actor"]), cue=p.get("cue") if p else None,
                              tier=p.get("tier") if p else None,
                              difficulty=t["difficulty"] if t else None)
            for dimension, name in dimensions.items():
                slices[dimension][str(name or "unknown")].update(c)
        overall.update(local)
        _cluster_add(clusters, view, local)
        dimensions = dict(half=window["half"], camera=view["camera"], source=view["source_type"],
                          league=view["league"], attempt=data["candidates"][str(mid)]["status"])
        if sample == "stress":
            dimensions["stress"] = window["reason"]
        for dimension, name in dimensions.items():
            slices[dimension][str(name)].update(local)
    uncertainty = {}
    if sample == "rate":
        for rate in GATES:
            a, b = RATES[rate]
            uncertainty[rate] = dict(one_sided_95_lower=_exact(overall[a], overall[b]),
                                     **{f"{kind}_p05": _cluster_ratio(groups, a, b)
                                        for kind, groups in clusters.items()})
    return dict(counts=dict(overall), rates=_rates(overall), uncertainty=uncertainty,
                clusters={k: len(v) for k, v in clusters.items()},
                timing_ms=dict(p50=_quantile(timing, .5), p95=_quantile(timing, .95)),
                named_precision_if_all_unverifiable_correct=fraction(
                    overall["team_actor_correct"] + overall["named_unverifiable"], overall["named_predictions"]),
                team_precision_if_all_unverifiable_correct=fraction(
                    overall["team_correct"] + overall["team_unverifiable"], overall["predicted"]),
                slices={key: {name: dict(counts=dict(c), rates=_rates(c)) for name, c in group.items()}
                        for key, group in slices.items()})


def _rating_errors(rows):
    if not rows:
        return dict(matched=0, mae={}, rmse={})
    mae, rmse = {}, {}
    for model in ("tactical", "vpg_only", "position_mean"):
        gaps = [r[model] - r["grade"] for r in rows]
        mae[model] = statistics.fmean(abs(d) for d in gaps)
        rmse[model] = math.sqrt(statistics.fmean(d * d for d in gaps))
    return dict(matched=len(rows), mae=mae, rmse=rmse)


def rating_scores(rows, grades, views):
    """Every comparison is paired on exactly the same fixture, person, role and grade."""
    matched, missing, eligible = [], Counter(), 0
    groups = defaultdict(lambda: defaultdict(list))
    for row in rows:
        actual = grades[row["id"]]
        if actual is None:
            missing["human_grade"] += 1
            continue
        if row["tactical"] is None:
            missing["tactical_abstention"] += 1
            continue
        eligible += 1
        absent = [model for model in ("vpg_only", "position_mean") if row[model] is None]
        if absent:
            missing.update(absent)
            continue
        item = {**row, "grade": actual}
        matched.append(item)
        for group in ("role", "league"):
            groups[group][row[group]].append(item)
    result = _rating_errors(matched)
    comparisons = {}
    for baseline in ("vpg_only", "position_mean"):
        clusters = _blocks()
        for row in matched:
            gap = abs(row["tactical"] - row["grade"]) - abs(row[baseline] - row["grade"])
            _cluster_add(clusters, views[row["match_id"]], dict(delta=gap, n=1))
        fixtures = clusters["fixture"]
        total = sum(v["delta"] for v in fixtures.values())
        worst = max(((total - v["delta"]) / (len(matched) - v["n"]) for v in fixtures.values()
                     if len(matched) > v["n"]), default=None)
        comparisons[baseline] = dict(
            beats=bool(matched and result["mae"]["tactical"] < result["mae"][baseline]),
            mean_delta=fraction(total, len(matched)), worst_leave_one_fixture_out_delta=worst,
            **{f"{kind}_delta_p95": _bootstrap(blocks, lambda b: sum(v["delta"] for v in b)
                                               / sum(v["n"] for v in b), upper=True)
               for kind, blocks in clusters.items()})
    return dict(result, registered=len(rows), missing=dict(missing), comparisons=comparisons,
                tactical_coverage=fraction(eligible, len(rows) - missing["human_grade"]),
                matched_fixtures=len({r["match_id"] for r in matched}),
                slices={k: {name: _rating_errors(v) for name, v in group.items()}
                        for k, group in groups.items()})


def verdict(missing, failed=(), **details):
    """A passing experiment authorizes review only. There is deliberately no DB writer."""
    status = "NOT_READY" if missing else ("THRESHOLDS_NOT_MET" if failed else "ELIGIBLE_FOR_REVIEW")
    return dict(version=VERSION, status=status, missing=sorted(set(missing)), failed=sorted(set(failed)),
                vod_tactical=None, ratings_activated=False, **details)


def decision(primary, grades, attempts, *, forecasts_sealed):
    """Keep the requested point gates separate from uncertainty diagnostics."""
    missing, failed = [], []
    if attempts["UNVERIFIED_ATTEMPT"]:
        missing.append("verified_candidate_attempts")
    if primary["counts"].get("continuous_windows", 0) < MIN_WINDOWS:
        missing.append("200_fully_observable_continuous_windows")
    for metric, minimum in GATES.items():
        value = primary["rates"][metric]
        if value is None:
            missing.append(metric + "_denominator")
        elif value < minimum:
            failed.append(metric)
    if not grades["matched"]:
        missing.append("matched_heldout_ratings")
    if not forecasts_sealed:
        missing.extend(("sealed_tactical_forecasts", "sealed_vpg_only_forecasts"))
    if grades["matched"] and grades["matched_fixtures"] < 2:
        missing.append("independent_rating_fixtures")
    for baseline, row in grades["comparisons"].items():
        if grades["matched"] and not row["beats"]:
            failed.append("rating_vs_" + baseline)
    for model in ("vpg_only", "position_mean"):
        if grades["missing"].get(model):
            missing.append("matched_" + model + "_forecasts")
    return missing, failed


def evaluate(data, resolved):
    require(not resolved["pending"], "Adjudication is incomplete")
    frozen = data["registration"]["payload"]["frozen"]
    views = {v["match_id"]: v for v in frozen["selected"]}
    primary = events(data, resolved["windows"])
    stress = events(data, resolved["windows"], "stress")
    grades = rating_scores(data["ratings"], resolved["grades"], views)
    attempts = Counter(run["status"] for run in data["candidates"].values())
    missing, failed = decision(primary, grades, attempts, forecasts_sealed=data["forecasts"] is not None)
    return verdict(missing, failed, inventory=frozen["inventory"], attempts=dict(attempts),
                   named_evidence_fixtures=sum(any(e["actor"] is not None for e in r["events"])
                                               for r in data["candidates"].values()),
                   agreement=resolved["agreement"], primary=primary, stress=stress, ratings=grades)
