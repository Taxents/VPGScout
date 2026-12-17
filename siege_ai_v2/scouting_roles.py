"""Descriptive FC 27 Clubs role evidence with field-specific denominators.

One appearance per fixture and account. A grade is a VPG report. Comparison
bands describe the other accounts in this snapshot, not player ability.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from math import floor
from statistics import median

from .scouting_form import LABELS


MIN_GAMES = 5
MIN_PEERS = 10
SHARES = ("passes", "tackles", "shots")


def submissions(db, fixtures, included, cutoff):
    """Only trust submission flags from a revision for this exact side and XI."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='lineup_revisions'").fetchone():
        return {}
    result = {}
    seen = set()
    for r in db.execute("""SELECT match_id,status,fingerprint,evidence_json FROM lineup_revisions
            WHERE julianday(observed_utc)<=julianday(?) ORDER BY julianday(observed_utc) DESC, rowid DESC""",
            (cutoff,)):
        mid, state, checksum, payload = r
        if mid in seen or mid not in fixtures:
            continue
        seen.add(mid)
        if state not in ("complete", "partial") or not isinstance(payload, str):
            continue
        if sha256(payload.encode()).hexdigest() != checksum:
            continue
        f = fixtures[mid]
        try:
            raw = json.loads(payload)
            meta = raw["meta"]
            if (meta["id"] != mid or meta["status"] != "complete"
                    or meta.get("forfeit") or meta.get("is_forfeit")
                    or [meta[key+"_score"] for key in ("home", "away")] != f["score"]
                    or meta["home_id"] == meta["away_id"]):
                continue
            for side, key in enumerate(("home", "away")):
                flag = meta.get(key+"_reported")
                if type(flag) is not bool or meta[key+"_slug"] != f["clubs"][side]:
                    continue
                users = [p["user_id"] for p in raw["players"] if p["team_id"] == meta[key+"_id"]
                         and p["match_id"] == mid]
                if not users or sorted(users) != sorted(p["uid"] for p in included[mid, side]):
                    continue
                result[mid, side] = flag
        except (ValueError, KeyError, TypeError):
            continue
    return result


def team_context(players, submitted=None):
    """Only calculate shares where every member of the relevant unit reported."""
    usable = [p for p in players if p["evidence"] == "observed"]
    row = dict(listed=len(players), graded=len(usable), populated=sum(bool(p["values"]) for p in usable),
               submitted=submitted)
    if (len(usable) != 11 or len(players) != 11 or len({p["uid"] for p in players}) != 11
            or sum(p["role"] == "GK" for p in usable) != 1):
        return row
    totals = {}
    for key in SHARES:
        unit = usable if key == "passes" else [p for p in usable if p["role"] != "GK"]
        values = [p["values"].get(key) for p in unit]
        if all(v is not None for v in values) and sum(values) > 0:
            totals[key] = sum(values)
    if totals:
        row["totals"] = totals
    return row


def measured(p):
    if p["evidence"] != "observed":
        return {}
    return {"grade": p["match_rating"], **p["values"]}


def describe(games, field):
    """Chronological pairs of (appearance, valid value), newest first."""
    if not games:
        return
    n = len(games)
    values = [v for _, v in games]
    total = sum(values)
    result = dict(n=n, total=round(total, 3), median=median(values),
                  mean=round(total/n, 3), low=min(values), high=max(values),
                  latest=values[0], fixture=games[0][0]["match_id"])
    if n >= MIN_GAMES:
        # How far can any one fixture move this particular average?
        result["withoutOne"] = [round((total-x)/(n-1), 3) for x in (max(values), min(values))]
        if n >= 10 and (games[4][0]["played"] > games[5][0]["played"]
                and (n == 10 or games[9][0]["played"] > games[10][0]["played"])):
            result["recent"] = round(sum(values[:5])/5, 3)
            result["previous"] = round(sum(values[5:10])/5, 3)
    if field in SHARES:
        shares = [(v, p["team"].get("totals", {}).get(field)) for p, v in games]
        complete = [(v, t) for v, t in shares if t]
        if complete:
            result["share"] = dict(n=len(complete), player=sum(v for v, _ in complete),
                                   unit=sum(t for _, t in complete))
    return result


def comparisons(roles):
    """Equal account weights. Compare like roles and exclude self, even at ties."""
    from bisect import bisect_left, bisect_right
    pools = defaultdict(list)
    grades = Counter()
    appearances = Counter()
    for (uid, role), item in roles.items():
        for key, stat in item["metrics"].items():
            if key == "grade":
                grades[role] += Fraction(str(stat["total"]))
                appearances[role] += stat["n"]
            if stat["n"] >= MIN_GAMES:
                pools[role, key].append(Fraction(str(stat["total"]))/stat["n"])
    for pool in pools.values():
        pool.sort()
    for (uid, role), item in roles.items():
        for key, stat in item["metrics"].items():
            stat.pop("rank", None)
            stat.pop("index", None)
            n_report = stat["n"]
            total = Fraction(str(stat["total"]))
            x = total / n_report
            # Match the desktop role index. All grades for other players in
            # the same position contribute once per fixture. No video input.
            if key == "grade" and (other := appearances[role]-n_report) >= 20:
                peer = (grades[role]-total)/other
                mark = min(99, max(15, 60 + 35*(x-peer)*n_report/(n_report+8)))
                stat["index"] = dict(value=floor(mark*10+Fraction(1,2))/10,
                                     reports=other, baseline=round(float(peer), 4))
            if stat["n"] < MIN_GAMES:
                continue
            pool = pools[role, key]
            n = len(pool)-1
            if n < MIN_PEERS:
                continue
            a, b = bisect_left(pool, x), bisect_right(pool, x)
            # A constant reference pool has no meaningful distribution.
            if pool[int(a == 0)] == pool[-1-int(b == len(pool))]:
                continue
            rank = dict(percentile=round(100*(a+(b-a-1)/2)/n), peers=n)
            stat["rank"] = rank
            if n_report <= MIN_GAMES or "high" not in stat or "low" not in stat:
                continue
            # Freeze every other account. Removing our largest and smallest
            # observations bounds the rank after any one fixture is removed.
            def percentile(removed):
                q = (total-Fraction(str(removed)))/(n_report-1)
                below = bisect_left(pool, q)-int(x < q)
                equal = bisect_right(pool, q)-bisect_left(pool, q)-int(x == q)
                return Fraction(50*(2*below+equal), n)
            low, high = percentile(stat["high"]), percentile(stat["low"])
            rank["withoutOne"] = [round(low), round(high)]
            if low >= 75:
                rank["stable"] = "upper"
            elif high <= 25:
                rank["stable"] = "lower"


def build(db, fixtures, appearances, cutoff):
    by_role = defaultdict(list)
    teams = defaultdict(list)
    for p, side in appearances:
        mid, uid = p["match_id"], p["uid"]
        teams[mid, side].append(p)
        by_role[uid, p["role"] or "Unknown"].append((p, side))
        fixtures[mid].setdefault("lineup", {})[uid] = [p["position"], measured(p).get("grade")]
    flags = submissions(db, fixtures, teams, cutoff)
    for mid, f in fixtures.items():
        if "lineup" in f:
            f["coverage"] = [team_context(teams[mid, s], flags.get((mid, s))) for s in (0, 1)]
    roles = {}
    for key, rows in by_role.items():
        rows.sort(key=lambda pair: (pair[0]["played"], pair[0]["match_id"]), reverse=True)
        valid = defaultdict(list)
        for p, side in rows:
            game = {k: p[k] for k in ("match_id", "played")}
            game["team"] = fixtures[p["match_id"]]["coverage"][side]
            for field, value in measured(p).items():
                valid[field].append((game, value))
        roles[key] = dict(metrics={k: describe(valid[k], k) for k in ("grade", *LABELS) if valid[k]},
                          positions=dict(Counter(p["position"] or "Unknown" for p, _ in rows)))
    comparisons(roles)
    output = defaultdict(dict)
    for (uid, role), item in roles.items():
        output[uid][role] = item
    return dict(output)
