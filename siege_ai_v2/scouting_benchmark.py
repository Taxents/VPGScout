"""Evaluate the same 6 Hz control decisions exposed in the player reports.

A change is timed at the new controller's first touch. Team always means
the releasing side. The reference colour mapping is not a prediction.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.stats import beta


def pair(pred, truth, tolerance):
    if not pred or not truth:
        return []
    gap = np.abs(np.subtract.outer([p["tick"] for p in pred], [t["tick"] for t in truth]))
    penalty = (min(gap.shape) + 1) * (tolerance + 1)
    left, right = linear_sum_assignment(np.where(gap <= tolerance, gap, penalty))
    return [(int(i), int(j)) for i, j in zip(left, right) if gap[i, j] <= tolerance]


def score(pred, truth, tolerance, *, pairs=None):
    pairs = pair(pred, truth, tolerance) if pairs is None else pairs
    hit = {i for i, _ in pairs}
    counts = Counter(predicted=len(pred), reference=len(truth), matched=len(pairs),
                     false_positive=len(pred)-len(pairs), missed=len(truth)-len(pairs))
    counts["duplicates"] = sum(i not in hit and any(abs(p["tick"]-t["tick"]) <= tolerance for t in truth)
                               for i, p in enumerate(pred))
    for k in ("team", "actor", "receiver", "outcome"):
        counts[k+"_observable"] = sum(t.get(k) is not None for t in truth)
        counts[k+"_claimed"] = sum(p.get(k) is not None for p in pred)
        for i, j in pairs:
            a, b = pred[i].get(k), truth[j].get(k)
            if b is None:
                counts[k+"_unverifiable"] += a is not None
            elif a is None:
                counts[k+"_abstained"] += 1
            elif a == b:
                counts[k+"_correct"] += 1
            else:
                counts[k+"_wrong"] += 1
    # A correct name on a mistaken change of side is not a correct credit.
    for name, fields in (("named", ("team", "outcome", "actor")),
                         ("receiving", ("team", "outcome", "receiver")),
                         ("exchange", ("team", "outcome")),
                         ("pair", ("team", "outcome", "actor", "receiver"))):
        def supplied(event):
            return all(event.get(k) is not None for k in fields)
        counts[name+"_claimed"] = sum(supplied(p) for p in pred)
        counts[name+"_observable"] = sum(supplied(t) for t in truth)
        counts[name+"_correct"] = sum(supplied(truth[j]) and
            all(pred[i].get(k) == truth[j][k] for k in fields) for i, j in pairs)
    counts["timing_ticks_total"] = sum(abs(pred[i]["tick"]-truth[j]["tick"]) for i, j in pairs)
    return counts


def summarize(groups):
    counts = Counter()
    for c in groups.values():
        counts.update(c)
    keys = {"precision": ("matched", "predicted"), "recall": ("matched", "reference"),
            "team_precision": ("team_correct", "predicted"), "team_recall": ("team_correct", "reference"),
            "actor_all": ("actor_correct", "reference")}
    for label in ("actor", "receiver", "outcome", "exchange", "named", "receiving", "pair"):
        keys[label+"_precision"] = (label+"_correct", label+"_claimed")
        keys[label+"_recall"] = (label+"_correct", label+"_observable")
    rates = {}
    rng = np.random.default_rng(27)
    for name, (num, den) in keys.items():
        valid = [(c[num], c[den]) for c in groups.values() if c[den]]
        bound = None
        if len(valid) >= 2:
            arr = np.array(valid)
            # Sample entire fixtures. This can be degenerate with zero errors.
            draws = rng.integers(len(arr), size=(2000, len(arr)))
            totals = arr[draws].sum(axis=1)
            bound = float(np.quantile(totals[:, 0]/totals[:, 1], .05))
        n, k = counts[den], counts[num]
        # The exact binomial calculation is a separate finite-sample sanity
        # check, never an assertion that actions in a match are independent.
        exact = float(beta.ppf(.05, k, n-k+1)) if k else (0.0 if n else None)
        rates[name] = dict(value=k/n if n else None, numerator=k, denominator=n,
                           contributing_fixtures=len(valid), exploratory_fixture_p05=bound,
                           independent_trials_lower95=exact)
    return dict(counts=dict(counts), rates=rates)


def decisions(data, stream="control", scope="change"):
    """Read model outputs without using labels, reviewer choices or VPG totals."""
    if scope not in ("change", "exchange"):
        raise ValueError("unknown decision scope")
    mapping = (data.get("tactics") or {}).get("orientation")
    if stream == "legacy":
        if scope != "change":
            raise ValueError("legacy stream only supports turnovers")
        mapping = (data.get("nameplates") or {}).get("orientation", mapping)
        for s in data["actions"]["spells"]:
            if s["outcome"] == "turnover":
                team = ("home", "away")[mapping ^ (s["slot"] // 11)] if mapping in (0, 1) else None
                yield dict(tick=s["received"], team=team, outcome="change")
        return
    if stream != "control" or not data.get("control") or not data.get("tactics"):
        raise ValueError("modern control report required, select legacy explicitly for old reports")
    control = data["control"]
    if control.get("publication") is not False or data["tactics"].get("publication") is not False:
        raise ValueError("expected review-only evidence")
    ss = control["spells"]
    sides = {p["uid"]: p["club"] for p in data["players"]}
    clubs = [data["match"][k] for k in ("home_team", "away_team")]
    if len(sides) != len(data["players"]) or len(set(clubs)) != 2 or any(
            type(u) is not int or u <= 0 or club not in clubs for u, club in sides.items()):
        raise ValueError("ambiguous participant or team")
    for e in control["edges"]:
        if e["result"] != "change" and not (scope == "exchange" and e["result"] == "transfer"):
            continue
        i = e["i"]
        if type(i) is not int or not 0 <= i < len(ss)-1:
            raise ValueError("invalid control reference")
        a, b = ss[i:i+2]
        if (any(type(e[k]) is not int or not 0 <= e[k] < 22 for k in ("source", "target"))
                or a["slot"] != e["source"] or b["slot"] != e["target"] or a["last"] != e["release"]
                or b["first"] != e["received"] or a["segment"] != b["segment"]
                or not 0 <= e["release"] < e["received"] < len(data["frames"])
                or e["result"] != a["outcome"] or not a["measured_last"] or not b["measured_first"]
                or a["slot"] == b["slot"] or e.get("via")
                or (e["source"]//11 != e["target"]//11) != (e["result"] == "change")):
            raise ValueError("control does not match the two endpoints")
        mapped = type(mapping) is int and mapping in (0, 1)
        def candidate(field, spell, tick):
            proof = e.get("candidates", {}).get(field)
            if not proof:
                return None
            uid = proof["uid"]
            if (not mapped or type(uid) is not int or uid <= 0 or proof["tick"] != tick
                    or proof["slot"] != spell["slot"] or proof["state"] != "candidate"
                    or proof.get("offset") != 0 or proof.get("readings", 0) < 2
                    or proof.get("direct") is not True or not proof["first"] <= tick <= proof["last"]
                    or sides.get(uid) != clubs[mapping ^ (spell["slot"] // 11)]):
                raise ValueError("candidate bound to wrong contact, person or club")
            return uid
        team = ("home", "away")[mapping ^ (e["source"] // 11)] if mapped else None
        actor = candidate("actor", a, e["release"])
        receiver = candidate("receiver", b, e["received"])
        if actor is not None and actor == receiver:
            raise ValueError("same person on both ends")
        yield dict(tick=e["received"], team=team, outcome=e["result"], actor=actor, receiver=receiver)


def breakdown(target, mid, pred, truth, pairs, clubs, roles, cues):
    """Partition a single time assignment. Never rematch by name or role.

    The claimed person's group owns a false credit. The reference person's
    group owns the miss. Difficulty exists only for reviewed events, so it
    can support recall but cannot partition unmatched model predictions.
    """
    selected = {i:j for i,j in pairs}
    reverse = {j:i for i,j in pairs}
    for label, rows, others, matches in (("precision",pred,truth,selected),("recall",truth,pred,reverse)):
        for i,event in enumerate(rows):
            partner = others[matches[i]] if i in matches else {}
            side = event.get("team")
            club = clubs[("home","away").index(side)] if side in ("home","away") else "unresolved"
            correct = bool(side and event["outcome"]==partner.get("outcome") and side==partner.get("team"))
            def record(category, value, metric, hit):
                bucket = target[label,category,value,metric][mid]
                bucket["total"] += 1
                bucket["correct"] += int(hit)
            record("team",club,"exchange",correct)
            record("outcome",event["outcome"],"exchange",correct)
            if label == "recall":
                record("difficulty",event.get("difficulty","unspecified"),"exchange",correct)
            for endpoint in ("actor","receiver"):
                uid = event.get(endpoint)
                if uid is None:
                    continue
                credit = correct and uid==partner.get(endpoint)
                record("team",club,endpoint,credit)
                record("listed_role",roles.get(uid) or "unspecified",endpoint,credit)
                if label=="precision":
                    record("cue",cues.get((event["tick"],endpoint),"unspecified"),endpoint,credit)
                else:
                    record("difficulty",event.get("difficulty","unspecified"),endpoint,credit)


def slices(target):
    results = {}
    for (label,category,value,metric), rows in sorted(target.items()):
        # A slice is an error diagnostic. Avoid a perfect grade on an empty
        # denominator or a claim that one good fixture represents a league.
        n = sum(r["total"] for r in rows.values())
        k = sum(r["correct"] for r in rows.values())
        entry = results.setdefault(label,{}).setdefault(category,{}).setdefault(value,{})
        entry[metric] = dict(numerator=k, denominator=n, value=k/n, fixtures=len(rows),
                             independent_trials_lower95=float(beta.ppf(.05,k,n-k+1)) if k else 0.)
    return results


def evaluate(doc, root):
    """Match by time before scoring names, teams or outcomes. Never publish."""
    tol = doc["tolerance_ticks"]
    stream, scope = doc.get("stream", "control"), doc.get("scope", "change")
    if type(tol) is not int or not 0 <= tol <= 12:
        raise ValueError("invalid preregistered tolerance")
    if stream not in ("control","legacy") or scope not in ("change","exchange"):
        raise ValueError("invalid benchmark configuration")
    if type(doc.get("windows")) is not list:
        raise ValueError("a list of review windows is required")
    groups = defaultdict(Counter)
    strata = defaultdict(lambda: defaultdict(Counter))
    attribution = defaultdict(lambda: defaultdict(Counter))
    seen = defaultdict(list)
    cache = {}
    excluded = 0
    for w in doc["windows"]:
        mid = w["fixture"]
        start, end = w["start"], w["end"]
        if (any(type(x) is not int for x in (mid, start, end)) or mid <= 0 or not 0 <= start < end
                or any(start < b and a < end for a, b in seen[mid])):
            raise ValueError("invalid or overlapping window")
        seen[mid].append((start, end))
        key = w["report"]
        if not isinstance(key,str) or len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("invalid report key")
        if mid not in cache:
            path = root / str(mid) / "history" / key
            record = json.loads((path/"refresh.json").read_bytes())
            raw = (path/"index.html").read_bytes()
            if (record["key"] != key or record["fixture"] != mid or record["revision"] != w["revision"]
                    or sha256(raw).hexdigest() != record["files"]["index.html"]):
                raise ValueError("changed report")
            data = json.JSONDecoder().raw_decode(raw.decode().split("const data=", 1)[1])[0]
            if data["id"] != mid or data["fps"] != 6:
                raise ValueError("mismatched timeline")
            clubs = [data["match"][side+"_team"] for side in ("home", "away")]
            roster = {p["uid"]: ("home", "away")[clubs.index(p["club"])] for p in data["players"]}
            roles = {p["uid"]:p.get("position") for p in data["players"]}
            cues = {(e["received"],k):p.get("cue") or "unspecified"
                    for e in data.get("control",{}).get("edges",[]) if e.get("candidates")
                    for k,p in e["candidates"].items()} if stream=="control" else {}
            cache[mid] = (key, data["revision"], len(data["frames"]), roster,
                          "dual" if data.get("peer_vod") else "single", list(decisions(data, stream, scope)),
                          clubs, roles, cues)
            del data
        pinned, revision, size, roster, camera, candidates, clubs, roles, cues = cache[mid]
        if pinned != key or revision != w["revision"] or end > size:
            raise ValueError("mismatched timeline")
        if w["observable"] is False:
            excluded += end-start
            continue
        if not isinstance(w.get("reviewers"),list) or not all(isinstance(s,str) for s in w["reviewers"]):
            raise ValueError("invalid reviewer list")
        reviewers = {s.strip().casefold() for s in w["reviewers"] if s.strip()}
        # Source-only reviews use the home/away scoreboard. The reviewer
        # cannot see the model's internal colours or its inferred alignment.
        fixture_sides = w.get("reference") == "fixture sides"
        judge = w.get("adjudicator")
        if (w["observable"] is not True or len(reviewers) < 2 or w.get("adjudicated") is not True
                or w.get("full_motion") is not True or not isinstance(w.get("changes"),list)
                or (not fixture_sides and w.get("mint") not in ("home", "away"))
                or (fixture_sides and (not isinstance(judge,str) or not judge.strip()
                    or judge.strip().casefold() in reviewers))):
            raise ValueError("requires independent full-motion adjudication")
        truth = []
        for t in w["changes"]:
            outcome = t.get("outcome", "change" if scope == "change" else None)
            if outcome == "turnover":
                outcome = "change"
            if (type(t["tick"]) is not int or not start <= t["tick"] < end
                    or t["team"] not in ("home", "away")
                    or t.get("difficulty","ordinary") not in
                       ("ordinary","contest","flight","restart","deflection","cut","other")
                    or outcome not in (("change",) if scope == "change" else ("transfer", "change"))
                    or any(t.get(k) is not None and (type(t[k]) is not int or t[k] <= 0)
                           for k in ("actor", "receiver"))):
                raise ValueError("invalid reference")
            other = "away" if t["team"] == "home" else "home"
            target = other if outcome == "change" else t["team"]
            if ((t.get("actor") is not None and roster.get(t["actor"]) != t["team"])
                    or (t.get("receiver") is not None and roster.get(t["receiver"]) != target)
                    or (t.get("actor") is not None and t["actor"] == t.get("receiver"))):
                raise ValueError("reference does not match the roster")
            truth.append(dict(t, outcome=outcome))
        if len({t["tick"] for t in truth}) != len(truth):
            raise ValueError("duplicate reference")
        pred = [e for e in candidates if start <= e["tick"] < end]
        pairs = pair(pred,truth,tol)
        counts = score(pred, truth, tol, pairs=pairs)
        breakdown(attribution,mid,pred,truth,pairs,clubs,roles,cues)
        counts["observable_ticks"] = end-start
        groups[mid].update(counts)
        strata[camera][mid].update(counts)
    return dict(status="development" if groups else "withheld", publication=False,
                stream=stream, scope=scope, unobservable_ticks=excluded, combined=summarize(groups),
                camera={name: summarize(g) for name, g in strata.items()},
                attribution=slices(attribution))


if __name__ == "__main__":
    import sys
    from .scouting_audit import DB
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_bytes()), DB.parent/"scouting-evidence"), indent=2))
