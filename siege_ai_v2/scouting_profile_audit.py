"""Audit a frozen recruitment directory against raw reports and the desktop index.

Read-only. A missing metric must stay missing all the way to the desktop.
Run after refreshing both outputs against the same source database.
"""
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
import argparse
import json
from math import floor
from pathlib import Path

from .scouting_audit import DB, reader
from .scouting_dossiers import restore, scoring_from_report
from .scouting_form import LABELS, sample
from .scouting_summary import load as load_summary


def check(ok, where, label):
    if not ok:
        raise ValueError(f"{where} inconsistent {label}")


def directory(database):
    folder = database.parent/"scouting-dossiers"
    page = (folder/"index.html").read_text(encoding="utf-8")
    payload, _ = json.JSONDecoder().raw_decode(page.split("const data=", 1)[1])
    with closing(reader(folder/"history.sqlite")) as db:
        saved = restore(db, payload["observed"])
    check(saved == {k:v for k,v in payload.items() if k != "audit"}, "directory", "snapshot")
    check(payload["fields"] == list(LABELS), "directory", "counter order")
    return payload


def desktop(row, record):
    role = row["primary_pos"]
    uid = row["uid"]
    key = uid, role
    metrics = record["metrics"]
    grade = metrics["grade"]
    summary = json.loads(row["stats_summary_json"])
    check(summary.get("basis") == "linked fixtures" and summary["account"]==uid, key, "identity")
    selected = [r for r in summary["roles"] if r["role"]==role]
    check(len(selected)==1, key, "role")
    item = selected[0]
    check(item["matches"]==sum(record["positions"].values()), key, "listed appearances")
    check(item["apps"]==row["total_apps"]==grade["n"], key, "graded appearances")
    check(item["index"]==row["vpg_index"]==grade.get("index",{}).get("value",0), key, "role index")
    if idx := grade.get("index"):
        check(idx["reports"]==item["peers"] and
              abs(idx["baseline"]-item["peer_grade"])<=0.00005001, key, "other grades")
    check(summary["field_reports"]==item["valid"], key, "counter coverage")
    for j,k in enumerate((*LABELS,"grade")):
        m = metrics.get(k)
        n = m["n"] if m else 0
        value = row["avg_rating" if k=="grade" else k]
        if k != "grade":
            check(item["valid"][j]==n and item["totals"][j]==(m["total"] if n else 0), key, k+" source")
        if n:
            expected = floor(Fraction(str(m["total"]))*100/n+Fraction(1,2))/100
            check(value==expected==item["avg" if k=="grade" else k], key, k+" mean")
        else:
            check(value is None, key, k+" missing count")


def by_role(videos):
    """Count video opportunities, separating repeat fixtures from repeated frames."""
    from .scouting_details import TEXT_CUES
    from .scouting_form import GROUP
    groups = defaultdict(Counter)
    repeated = defaultdict(set)
    empty = 0
    for mid, summary in videos.items():
        check(int(mid)==summary["fixture"], mid, "video fixture")
        for uid, player in summary["players"].items():
            role = GROUP.get(player["role"],player["role"]) or "Unknown"
            detail = player.get("detail") or {}
            actions = detail.get("actions", [])
            positions = detail.get("positions", [])
            resolved = [a for a in actions if a.get("outcome") in ("opponent","teammate")]
            g = groups[role]
            g["listed"] += 1
            g["actions"] += len(actions)
            g["positions"] += len(positions)
            g["unknown"] += sum(a.get("outcome")=="unclear" for a in actions)
            g["controls"] += sum(a["group"]=="control" for a in actions)
            g["text_at_action"] += sum(a["proof"]["textAt"] for a in actions)
            g["text_at_position"] += sum(p["cue"] in TEXT_CUES for p in positions)
            g["trigger"] += sum("trigger" in p for p in positions)
            g["response"] += sum(p.get("response") not in (None,"unobserved") for p in positions)
            if not actions and not positions:
                empty += 1
            for key, present in (
                ("named", actions), ("resolved", resolved), ("offball", positions),
                ("on_frame", any(a["proof"]["textAt"] for a in actions)),
                ("text_resolved", any(a["proof"]["textAt"] for a in resolved)),
                ("position_text", any(p["cue"] in TEXT_CUES for p in positions)),
            ):
                if present:
                    repeated[int(uid),role,key].add(int(mid))
    for (_,role,key),ids in repeated.items():
        if len(ids)>=2:
            groups[role]["repeat_"+key] += 1
    return dict(groups=dict(groups), total=sum(groups.values(),Counter()), empty=empty)


def audit(database, expected=None):
    data = directory(database)
    counts = Counter()
    seen = set()
    roles = {(int(uid),role):v for uid,groups in data["roles"].items()
             for role,v in groups.items() if "grade" in v["metrics"]}
    fields = defaultdict(Counter)
    accounts = set()
    with closing(reader(database)) as conn:
        conn.execute("BEGIN")
        originals = {(r["match_id"],r["uid"]):r for r in sample(conn) if r["lineup_linked"]}
        actual = set()
        for uid, name, mid, side, role, stats, status in data["players"]:
            key = mid, uid
            check(key not in actual and key in originals, key, "appearance")
            p = originals[key]
            actual.add(key)
            f = data["fixtures"][str(mid)]
            check((name,role,f["clubs"][side],f["names"][side])==
                  (p["username"],p["role"],p["team_slug"],p["club"]), key, "role or club")
            grade = p["match_rating"] if p["evidence"]=="observed" else None
            check(f["lineup"][str(uid)]==[p["position"],grade], key, "listed position or grade")
            check(status==("grade only" if p["grade_only"] else p["evidence"]), key, "status")
            check(stats==([p["values"].get(k) for k in LABELS] if p["values"] else None), key, "counts")
            if grade is not None:
                fields[uid, role]["grade"] += 1
                counts["valid_grades"] += 1
            if stats:
                accounts.add(uid)
                for k,v in p["values"].items():
                    fields[uid,role][k] += 1
                    fields[uid,role][k+"_sum"] += v
            counts[status] += 1
        check(actual==set(originals), "directory", "source coverage")
        counts["linked"] = len(actual)
        counts["players"] = len(data["roles"])
        counts["players_with_counts"] = len(accounts)
        for row in conn.execute("SELECT * FROM studio_role_rows"):
            key = row["uid"],row["primary_pos"]
            check(key in roles and key not in seen, key, "desktop role")
            record = roles[key]
            desktop(row, record)
            seen.add(key)
            for k in ("grade", *LABELS):
                m = record["metrics"].get(k)
                check((m["n"] if m else 0)==fields[key][k], key, k+" sample")
                if not m:
                    continue
                rank = m.get("rank",{})
                if k!="grade":
                    check(m["total"]==fields[key][k+"_sum"], key, k+" total")
                    if rank.get("stable"):
                        counts["stable_counter_bands"] += 1
                counts["peer_ranks"] += bool(rank)
                counts["displayed_means"] += 1
                counts["role_indexes"] += "index" in m
        check(seen==set(roles)==set(fields), "directory", "graded roles")
    counts["graded_roles"] = len(seen)
    counts["graded_players"] = len({k[0] for k in seen})
    counts["roles_with_tendencies"] = sum(any(m.get("rank",{}).get("stable") for k,m in r["metrics"].items()
                                              if k!="grade") for r in roles.values())
    counts["videos"] = len(data["videos"])
    if expected is not None:
        check(counts["videos"]==expected, "directory", "number of videos")
    for mid, summary in data["videos"].items():
        folder = database.parent/"scouting-evidence"/mid
        key = data["fixtures"][mid]["report"]
        check(len(key)==64 and all(t in "0123456789abcdef" for t in key), mid, "report key")
        record = json.loads((folder/"refresh.json").read_bytes())
        check(record["key"]==key, mid, "revision")
        for where in (folder, folder/"history"/key):
            check(load_summary(where,record)==summary, mid, "video summary")
        goals = data["fixtures"][mid].get("scoreChanges")
        check(goals is not None and goals==scoring_from_report(folder/"history"/key,summary),mid,"score links")
        counts["score_changes"] += len(goals)
        counts["score_replays"] += sum(g["moment"] is not None for g in goals)
        counts["score_source_only"] += sum(g["moment"] is None for g in goals)
        for uid, p in summary["players"].items():
            check((int(mid),int(uid)) in actual, mid, "video account")
            counts["video_appearances"] += 1
    return dict(counts)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=DB)
    cli.add_argument("--expect", type=int)
    cli.add_argument("--out", type=Path)
    cli.add_argument("--by-role", type=Path, help="Save a breakdown of provisional evidence by registered role")
    args = cli.parse_args()
    result = audit(args.db, args.expect)
    if args.by_role:
        breakdown = by_role(directory(args.db)["videos"])
        check(breakdown["total"].get("listed",0)==result.get("video_appearances",0),"directory","role coverage")
        args.by_role.write_text(json.dumps(breakdown,indent=2),encoding="utf-8")
    if args.out:
        args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
