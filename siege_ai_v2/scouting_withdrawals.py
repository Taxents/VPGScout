"""Withdraw an unsafe automatic name from one fixture, or undo that decision.

The local ledger holds no positive player credits. A withdrawal survives a
replacement view of the same fixture. Only the current directory and report
are rebuilt. Prior snapshots remain available with their original hashes.
"""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .scouting_audit import DB, reader


def ledger(database):
    from siege_engine.store import enabled
    if enabled(database):
        return database
    return database.parent/"scouting-dossiers"/"identity-holds.sqlite"


def read_state(c, mid, uid):
    row = c.execute("""SELECT id, withheld FROM identity_holds WHERE fixture=? AND uid=?
                       ORDER BY id DESC LIMIT 1""",(mid,uid)).fetchone()
    return (row[0],bool(row[1])) if row else (0,False)


def active(database, mid):
    path = ledger(database)
    if not path.is_file():
        return []
    with closing(reader(path)) as c:
        return [r[0] for r in c.execute("""SELECT uid FROM identity_holds WHERE id IN
            (SELECT max(id) FROM identity_holds WHERE fixture=? GROUP BY uid)
            AND withheld=1 ORDER BY uid""",(mid,))]


def current(database, mid, uid):
    from .scouting_refresh import fresh
    from .scouting_summary import load
    if type(mid) is not int or mid<=0 or type(uid) is not int or uid<=0:
        raise ValueError("positive fixture and account IDs required")
    if ledger(database)==database:
        with closing(reader(database)) as c:
            row=c.execute("""SELECT r.report_key,r.revision_sha,m.username
                FROM video_active JOIN match_video_runs r USING(match_id,revision_sha)
                JOIN video_participants p USING(match_id,revision_sha)
                JOIN player_matches m USING(match_id,vpg_user_id)
                WHERE match_id=? AND p.vpg_user_id=?""",(mid,uid)).fetchone()
            if not row:
                raise ValueError("account has no active video fixture")
            previous,held=read_state(c,mid,uid)
            return dict(fixture=mid,uid=uid,name=row[2],report=row[0],revision=row[1],
                        previous=previous,withheld=held,refresh_needed=False)
    root = database.parent/"scouting-evidence"/str(mid)
    record = json.loads((root/"refresh.json").read_bytes())
    if record["fixture"]!=mid or record.get("staging_only") or not fresh(root,record["key"]):
        raise ValueError("the current report cannot be verified")
    summary = load(root,record)
    if not summary or str(uid) not in summary["players"]:
        raise ValueError("account is absent from the reported lineup")
    card = summary["players"][str(uid)]
    previous, withheld = 0, False
    if ledger(database).is_file():
        with closing(reader(ledger(database))) as c:
            previous, withheld = read_state(c,mid,uid)
    return dict(fixture=mid, uid=uid, name=card["name"], report=record["key"],
                revision=record["revision"], previous=previous, withheld=withheld,
                refresh_needed=withheld!=bool(card.get("withdrawn")))


def record(database, mid, uid, report, previous, withheld, author, reason):
    """Compare-and-set a recorded decision. Never alter the underlying grades."""
    if (type(previous) is not int or previous<0 or type(withheld) is not bool
            or not all(isinstance(s,str) and 0<len(s.strip())<=500 for s in (author,reason))):
        raise ValueError("supply the last decision, reviewer and reason")
    status = current(database, mid, uid)
    if status["report"]!=report or status["refresh_needed"]:
        raise ValueError("stale report, refresh the fixture first")
    if ledger(database)==database:
        from siege_engine.publication import Decision, decide
        from siege_engine.store import connect
        with closing(connect(database)) as c:
            decide(c,Decision(mid,uid,status["revision"],previous,withheld,author.strip(),reason.strip()))
            return read_state(c,mid,uid)[0]
    with closing(sqlite3.connect(ledger(database),timeout=2)) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS identity_holds(
          id INTEGER PRIMARY KEY,fixture INTEGER NOT NULL,uid INTEGER NOT NULL,
          report TEXT NOT NULL,revision TEXT NOT NULL,withheld INTEGER NOT NULL CHECK(withheld IN (0,1)),
          author TEXT NOT NULL,reason TEXT NOT NULL,previous INTEGER NOT NULL,
          created TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(fixture,uid,previous));
        """)
        c.execute("BEGIN IMMEDIATE")
        seen, state = read_state(c,mid,uid)
        if previous!=seen or state==withheld:
            raise ValueError("stale or duplicate review decision")
        item = c.execute("""INSERT INTO identity_holds
            (fixture,uid,report,revision,withheld,author,reason,previous)
            VALUES(?,?,?,?,?,?,?,?)""",
            (mid,uid,report,status["revision"],int(withheld),author.strip(),reason.strip(),previous))
        c.commit()
        return item.lastrowid


def suppress(identity, users, roster, size):
    """Remove candidate readings and prevent the same ticks promoting a rival."""
    blocked = set(users) & set(roster)
    if not blocked:
        return
    removed = defaultdict(set)
    def keep(rows):
        safe = []
        for r in rows:
            if r["uid"] not in blocked:
                safe.append(r)
                continue
            if (not 0<=r["slot"]<22 or not 0<=r["start"]<r["end"]<=size or
                    any(not r["start"]<=t<r["end"] for t in r["ticks"])):
                raise ValueError("unbound source evidence")
            removed[r["slot"]].update(r["ticks"])
        return safe
    for field in ("intervals","text_windows","controller_leads","joint","nickname_windows","palette"):
        if field in identity:
            identity[field] = keep(identity[field])
    if identity.get("broadcast",{}).get("windows"):
        identity["broadcast"]["windows"] = keep(identity["broadcast"]["windows"])
    identity["withdrawn"] = sorted(blocked)
    identity["blocked_ticks"] = [[k,sorted(v)] for k,v in sorted(removed.items())]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("status","withdraw","undo","refresh"))
    parser.add_argument("fixture",type=int)
    parser.add_argument("uid",type=int)
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--report")
    parser.add_argument("--previous",type=int)
    parser.add_argument("--author")
    parser.add_argument("--reason")
    args = parser.parse_args()
    db = args.db.resolve()
    pair = args.fixture,args.uid
    state = current(db,*pair)
    if args.command=="status":
        print(json.dumps(state,indent=2))
        return
    if ledger(db)==db:
        if args.command=="refresh":
            from siege_engine.publication import reconcile
            from siege_engine.store import connect
            with closing(connect(db)) as c:
                reconcile(c)
        else:
            record(db,*pair,args.report,args.previous,args.command=="withdraw",args.author,args.reason)
        print(json.dumps(current(db,*pair),indent=2))
        return
    from .scouting_name_scan import guard
    from .scouting_report_cache import active_sources
    from .scouting_pipeline import pipeline
    guard()
    sources = active_sources(db)
    if not any(path.name==state["revision"] and
               json.loads((path/"manifest.json").read_bytes())["fixture"]==args.fixture for path in sources):
        raise ValueError("rebuild the current tracking revision before changing its report")
    if args.command!="refresh":
        decision = record(db,*pair,args.report,args.previous,args.command=="withdraw",args.author,args.reason)
        print(f"Recorded local decision {decision}. If rebuilding is interrupted, run refresh.",flush=True)
    pipeline(db,sources,guard,offline=True)
    state = current(db,*pair)
    if state["refresh_needed"]:
        raise ValueError("review changed while rebuilding")
    print(json.dumps(state,indent=2))


if __name__=="__main__":
    main()
