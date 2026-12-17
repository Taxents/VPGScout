"""Fixture-scoped history using the same evidence rules as the desktop profile."""
from collections import Counter
from statistics import median
from .scouting_form import GROUP,FIELDS,LABELS,sample


def earlier(db,fixture,players,history_rows=None):
    # A fixture belongs to the archive, even if its team has no valid reports.
    # Do not let a later match, including one on the same evening, leak in.
    data=sample(db) if history_rows is None else history_rows
    ix={(r["match_id"],r["uid"]):r for r in data if r["match_id"]==fixture}
    results={}
    for player in players:
        uid=player["uid"]
        current=ix.get((fixture,uid))
        role=GROUP.get(player["position"],player["position"])
        player["evidence"]=current["evidence"] if current else "unavailable"
        player["reported"]=bool(current and current["evidence"]=="observed")
        player["grade_only"]=bool(current and current.get("grade_only"))
        if not player["reported"]:
            player["rating"]=None
        history=[r for r in data if current and r["uid"]==uid and r["role"]==role
                 and r["day"]<current["day"]]
        history.reverse()
        rated=[r for r in history if r["evidence"]=="observed"]
        metrics={}
        for field,label in zip(FIELDS,LABELS,strict=True):
            values=[r["values"][label] for r in rated if label in r["values"]]
            if values:
                metrics[field]=dict(median=median(values),n=len(values),
                                    mean=round(sum(values)/len(values),2))
            if not player["reported"] or label not in current["values"]:
                player[label]=None
        results[uid]=dict(role=role,matches=len(history),reported=len(rated),
            clubs=dict(Counter(r["club"] for r in history)),metrics=metrics,
            fixtures=[r["match_id"] for r in history],
            excluded=dict(Counter(r["evidence"] for r in history if r["evidence"]!="observed")))
    return results
