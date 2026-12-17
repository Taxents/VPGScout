"""Atomic, retryable publication of immutable evidence into the native index.

Stage the raw records first. The live pointer and all affected player projections
change together in one short transaction. Fitting and file IO happen beforehand.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager, closing
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import time

from siege_ai_v2.scouting_focus import TITLES
from siege_ai_v2.scouting_withdrawals import read_state
from .store import canonical, advance, connect, context, install, table, version, write
from .scouting.profiles import Contribution, project
from .scouting.value import Models
from .scouting.run import archived, Run
from .tracking.timeline import checksum


class Conflict(RuntimeError):
    """The view being edited no longer describes the active evidence."""


@dataclass(frozen=True)
class Decision:
    mid: int
    uid: int
    revision: str
    previous: int
    withheld: bool
    author: str = "Studio"
    reason: str = "Fixture identity review"

    def check(self,c):
        if (type(self.withheld) is not bool or not all(type(v) is int and v>0 for v in (self.mid,self.uid))
                or type(self.previous) is not int or self.previous<0
                or not all(0<len(v.strip())<=500 for v in (self.author,self.reason))):
            raise ValueError("Invalid identity decision")
        old,held=read_state(c,self.mid,self.uid)
        row=c.execute("""SELECT report_key FROM video_active a JOIN match_video_runs r
                       USING(match_id,revision_sha) JOIN video_participants p USING(match_id,revision_sha)
                       WHERE match_id=? AND revision_sha=? AND p.vpg_user_id=?""",
                      (self.mid,self.revision,self.uid)).fetchone()
        if not row or self.previous!=old or self.withheld==held:
            raise Conflict("The selected participant, fixture or review state changed")
        return row[0]


def stage(c,root,run):
    """An interrupted staging operation never becomes visible in the card."""
    p=Path(root)/run.header[15]
    if (p.resolve().parent!=(Path(root)/"timelines"/str(run.mid)).resolve()
            or p.name!=run.revision+".npz" or checksum(p)!=run.header[16]):
        raise ValueError("Timeline and prepared run differ")
    with write(c):
        if context(c,run.mid)["sha"]!=run.header[5]:
            raise Conflict("Lineup changed during video analysis")
        prior=c.execute("SELECT timeline_sha FROM match_video_runs WHERE match_id=? AND revision_sha=?",
                        (run.mid,run.revision)).fetchone()
        if prior:
            if prior[0]!=run.header[16]:
                raise Conflict("Timeline changed under a fixed revision")
            return False
        c.execute("""INSERT INTO match_video_runs(match_id,revision_sha,source_key,source_type,source_revision,
                  roster_sha,report_key,engine_version,league_slug,season,played,live_ticks,supported_ticks,
                  direct_ticks,max_gap_ticks,timeline_path,timeline_sha,processing_sec,status,evidence_json)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",run.header)
        c.executemany("INSERT INTO video_participants VALUES(?,?,?,?,?,?,?)",run.participants)
        c.executemany("INSERT INTO video_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",run.events)
        suppressed={r[0] for r in c.execute("SELECT uid FROM video_suppressed WHERE fixture=?",(run.mid,))}
        c.executemany("INSERT INTO video_credits VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ((*row,int(row[1] in suppressed)) for row in run.credits))
        return True


@contextmanager
def snapshot(c):
    if c.in_transaction:
        raise RuntimeError("Publication started during another transaction")
    c.execute("BEGIN")
    try:
        yield version(c)
    finally:
        c.rollback()


def _impressive_tag(kind,outcome,data,value):
    """Identify data-proven standout moments (low-xG finishes, killer/line-breaking passes, dribbles, stops)."""
    if (tag:=data.get("major")) in TITLES:
        return tag
    xg=(value or {}).get("xg")
    xt=(value or {}).get("xt_created")
    if kind=="shot":
        orig=data.get("origin") or []
        ox=float(orig[0]) if len(orig)>=2 else 100.0
        if outcome=="success":
            if (xg is not None and xg<=0.20) or ox<=86.0:
                return "low_xg"
            return "goal"
        if float(data.get("speed") or 0.0)>=26.0 and ox<=86.0:
            return "long_shot"
    elif kind=="pass" and outcome=="success":
        orig=data.get("origin") or []
        dest=data.get("destination") or []
        dx=(float(dest[0])-float(orig[0])) if len(orig)>=2 and len(dest)>=2 else 0.0
        dest_x=float(dest[0]) if len(dest)>=2 else 0.0
        if data.get("future_shot") or data.get("assist_tick") is not None:
            return "assist"
        if (xt is not None and xt>=0.035) or (data.get("line_break") and dest_x>=74.0 and dx>=14.0):
            return "killer_pass"
        if data.get("line_break") and dx>=15.0:
            return "line_break"
        if data.get("pressure") and dx>=14.0 and dest_x>=62.0:
            return "pressure_pass"
    elif kind=="control":
        if data.get("progressive") and (data.get("box") or int(data.get("samples") or 0)>=10):
            return "dribble"
    elif kind=="duel" and outcome=="success":
        return "last" if data.get("last_defender") else "duel_win"
    elif kind=="won" and outcome=="success":
        if data.get("counter_stopped"):
            return "counter_stop"
    elif kind=="claim" and outcome=="success":
        return "claim"
    return None


def _load(c,wanted,held,uid=None):
    """Read the exact revisions about to go live, including an optional undo."""
    blocks=defaultdict(dict)
    raw_credits=[]
    for mid,rev in sorted(wanted.items()):
        source,report,league,season,date,body=c.execute("""SELECT source_key,report_key,league_slug,
             season,played,evidence_json FROM match_video_runs
             WHERE match_id=? AND revision_sha=? AND status='PUBLISHED'""",(mid,rev)).fetchone()
        run=json.loads(body)
        blocks[season][mid]=run["training"]
        people={user:dict(side=side,role=role,job=job,season=season,league=league)
                for user,side,role,job in c.execute("""SELECT vpg_user_id,side,role_code,job
                    FROM video_participants WHERE match_id=? AND revision_sha=?""",(mid,rev))
                if (mid,user) not in held and (uid is None or uid==user)}
        if not people:
            continue
        sql="""SELECT e.event_id,e.event_type,e.outcome,e.data_json,e.tick_start,e.clock_sec,e.source_us,
                      v.vpg_user_id,v.duty,v.evidence_tier FROM video_events e
                      JOIN video_credits v ON v.event_id=e.event_id
                      WHERE e.match_id=? AND e.revision_sha=?"""
        args=(mid,rev)
        if uid is not None:
            sql+=" AND v.vpg_user_id=?"
            args+= (uid,)
        for key,kind,outcome,raw,tick,clock,stamp,user,duty,tier in c.execute(
                sql+" ORDER BY e.tick_start,e.event_id,v.vpg_user_id,v.duty",args):
            if user not in people:
                continue
            info=people[user]
            data=json.loads(raw)
            meta=dict(mid=mid,date=date,season=season,key=report,league=league,role=info["role"],
                      at=tick,clock=clock,vod=source,time=stamp/1e6,
                      versus=run["teams"][1-info["side"]],event=key)
            raw_credits.append((key,mid,user,duty,tier,kind,outcome,data,info,meta))
    models={season:Models(rows) for season,rows in blocks.items()}
    credits=[]
    for key,mid,user,duty,tier,kind,outcome,data,info,meta in raw_credits:
        clip=None
        if duty=="actor" and tier==1:
            value=models[info["season"]].amounts(mid,kind,outcome,data) if kind in ("shot","pass") else None
            tag=_impressive_tag(kind,outcome,data,value)
            if tag in TITLES:
                clip={**meta,"title":TITLES[tag],"kind":tag}
        credits.append(Contribution(key,mid,user,duty,tier,kind,outcome,data,info,clip))
    amounts=[]
    if uid is None:
        for season,model in models.items():
            if not any(v["available"] for v in model.summary.values()):
                continue
            for mid in sorted(blocks[season]):
                for key,kind,outcome,raw in c.execute("""SELECT event_id,event_type,outcome,data_json
                           FROM video_events WHERE match_id=? AND revision_sha=?
                           AND event_type IN ('shot','pass') AND outcome IN ('success','failure')""",
                        (mid,wanted[mid])):
                    data=json.loads(raw)
                    value=model.amounts(mid,kind,outcome,data)
                    if not value:
                        continue
                    xg=value.get("xg")
                    xa=xg if data.get("assist_tick") is not None else None
                    amounts.append((key,xg,xa,value.get("xt"),value.get("xt_created"),
                                    value.get("xt_conceded")))
    return (*project(blocks,credits,models=models),amounts)


def _delta(c,table,rows,keylen,uid=None,revision=False):
    """Compare unversioned content in the read snapshot before reserving a writer."""
    columns=[r[1] for r in c.execute(f"PRAGMA table_info({table})")]
    if revision:
        assert columns.pop()=="updated_revision"
    where,args=("",()) if uid is None else (" WHERE vpg_user_id=?",(uid,))
    old={r[:keylen]:r for r in c.execute(f"SELECT {','.join(columns)} FROM {table}"+where,args)}
    changed=[]
    for row in rows:
        key=row[:keylen]
        if old.pop(key,None)!=row:
            changed.append(row)
    keys=columns[:keylen]
    delete=f"DELETE FROM {table} WHERE "+" AND ".join(k+"=?" for k in keys)
    names=columns+(["updated_revision"] if revision else [])
    marks=",".join("?" for _ in names)
    insert=f"INSERT INTO {table} VALUES({marks}) ON CONFLICT({','.join(keys)}) DO UPDATE SET "
    insert+=",".join(f"{k}=excluded.{k}" for k in names[keylen:])
    return delete,list(old),insert,changed,revision


def _prepare(c,wanted,held,decision):
    user=decision.uid if decision else None
    profiles,metrics,highlights,models,amounts=_load(c,wanted,held,user)
    # File cache changes have their own revision. A concurrent encoder must
    # not cause a stale profile to overwrite a just-completed download.
    cache={e:(p,h,n) for e,p,h,n in c.execute("SELECT event_id,local_mp4_path,sha256,bytes FROM video_clip_cache")}
    highlights=[(*r,*cache.get(r[2],(None,None,None))) for r in highlights]
    diffs=[_delta(c,"player_video_observations",profiles,4,user,True),
           _delta(c,"video_metric_values",metrics,5,user)]
    if not decision:
        diffs.append(_delta(c,"video_value_models",[(k,canonical(v)) for k,v in models.items()],1,revision=True))
        if table(c,"video_event_values"):
            diffs.append(_delta(c,"video_event_values",amounts,1))
    # All three priorities of a changed user must be replaced as a set, since
    # reordering two of them would otherwise break the unique event key.
    sql="SELECT * FROM player_highlights"
    old=defaultdict(list)
    new=defaultdict(list)
    for row in c.execute(sql+(" WHERE vpg_user_id=?" if user else "")+" ORDER BY priority",(user,) if user else ()):
        old[row[0]].append(row)
    for row in highlights:
        new[row[0]].append(row)
    touched=sorted(k for k in set(old)|set(new) if old[k]!=new[k])
    diffs.append(("DELETE FROM player_highlights WHERE vpg_user_id=?",[(k,) for k in touched],
                  "INSERT INTO player_highlights VALUES(?,?,?,?,?,?,?,?,?)",
                  [row for k in touched for row in new[k]],False))
    return diffs


def _publish(c,changes,decision=None,*,remove=(),refresh=False,guard=None,before_commit=None):
    start=time.monotonic()
    if decision and (changes or remove):
        raise ValueError("A decision must reference the currently active revision")
    with snapshot(c) as observed:
        current=dict(c.execute("SELECT match_id,revision_sha FROM video_active"))
        changed={mid:rev for mid,rev in changes.items() if current.get(mid)!=rev}
        wanted={k:v for k,v in current.items() if k not in remove}
        wanted.update(changed)
        if wanted==current and not (decision or refresh):
            return dict(revision=observed,changed=0,writer_ms=0,elapsed_ms=0)
        held=set(c.execute("SELECT fixture,uid FROM video_suppressed"))
        if decision:
            decision.check(c)
            (held.add if decision.withheld else held.discard)((decision.mid,decision.uid))
        diffs=_prepare(c,wanted,held,decision)
    begin=time.monotonic()
    affected=0
    with write(c):
        if version(c)!=observed:
            raise Conflict("Video revision changed during compilation")
        if guard:
            guard(c)
        for mid,rev in changed.items():
            ref=c.execute("SELECT roster_sha FROM match_video_runs WHERE match_id=? AND revision_sha=?",
                          (mid,rev)).fetchone()
            if not ref or context(c,mid)["sha"]!=ref[0]:
                raise Conflict("Lineup or result changed before publication")
        if decision:
            d=decision
            report=d.check(c)
            c.execute("""INSERT INTO identity_holds(fixture,uid,report,revision,withheld,author,reason,previous)
                         VALUES(?,?,?,?,?,?,?,?)""",
                      (d.mid,d.uid,report,d.revision,int(d.withheld),d.author,d.reason,d.previous))
            c.execute("""UPDATE video_credits SET withheld=? WHERE vpg_user_id=? AND event_id IN
                         (SELECT event_id FROM video_events WHERE match_id=?)""",(int(d.withheld),d.uid,d.mid))
            if table(c,"player_tactical_match"):
                c.execute("""UPDATE player_tactical_match SET withheld=?
                             WHERE match_id=? AND vpg_user_id=?""",(int(d.withheld),d.mid,d.uid))
        c.executemany("DELETE FROM video_active WHERE match_id=?",((k,) for k in remove))
        c.executemany("""INSERT INTO video_active VALUES(?,?) ON CONFLICT(match_id)
                         DO UPDATE SET revision_sha=excluded.revision_sha""",changed.items())
        revision=advance(c)
        for delete,removed,insert,rows,marked in diffs:
            affected+=len(removed)+len(rows)
            c.executemany(delete,removed)
            c.executemany(insert,((*r,revision) for r in rows) if marked else rows)
        # Mirror only the count on old summary rows. Video evidence does
        # not change the VPG grade, peer model or any user-authored fields.
        if table(c,"studio_role_rows") and table(c,"player_ratings"):
            _,gone,_,new,_=next(d for d in diffs if d[0].startswith("DELETE FROM player_video_observations "))
            ids=sorted({r[0] for group in (gone,new) for r in group if r[2:4]==("","ALL")})
            if ids:
                c.execute("""WITH affected AS (
                    SELECT DISTINCT r.username,coalesce(v.apps,0) n
                    FROM json_each(?) j JOIN studio_role_rows r ON r.uid=j.value
                    LEFT JOIN studio_video_apps v ON v.uid=r.uid AND v.slug='' AND v.role='ALL')
                    UPDATE player_ratings AS p SET vod_apps=a.n,vod_summary_json=json_object('vod_apps',a.n)
                    FROM affected a WHERE p.username=a.username AND p.vod_apps IS NOT a.n""",
                    (canonical(ids),))
        if before_commit:
            before_commit(c)
    end=time.monotonic()
    return dict(revision=revision,changed=affected,writer_ms=round((end-begin)*1000,2),
                elapsed_ms=round((end-start)*1000,2))


def publish(c,root,runs,*,guard=None,before_commit=None,refresh=False):
    changes={}
    for run in runs:
        stage(c,root,run)
        if run.published:
            if run.mid in changes and run.revision!=changes[run.mid]:
                raise ValueError("Choose one revision per fixture")
            changes[run.mid]=run.revision
    result=_publish(c,changes,guard=guard,before_commit=before_commit,refresh=refresh)
    # A rejected review run and a repeated delivery have no live pointer to
    # switch. They still need a transactional acknowledgement for the lease.
    if result["elapsed_ms"]==0 and before_commit:
        with write(c):
            if guard:
                guard(c)
            before_commit(c)
    if changes and table(c,"team_match_tactics"):
        try:
            from .tactics.backfill import backfill_all_active
            backfill_all_active(c,root,only_mids=set(changes))
        except Exception:
            pass
    if changes:
        try:
            from .cloud.sync import upload_match_async
            db_file=c.execute("PRAGMA database_list").fetchone()
            if db_file and db_file[2]:
                for mid in changes:
                    upload_match_async(db_file[2],mid)
        except Exception:
            pass
    return result


def decide(c,decision,*,before_commit=None):
    return _publish(c,{},decision,before_commit=before_commit)


def reconcile(c):
    """Retire outdated reports while retaining their unmodified provenance."""
    bad=[]
    for mid,expected in c.execute("SELECT match_id,roster_sha FROM video_active JOIN match_video_runs USING(match_id,revision_sha)"):
        try:
            if context(c,mid)["sha"]==expected:
                continue
        except ValueError:
            pass
        bad.append(mid)
    return _publish(c,{},remove=bad)


def import_reports(path,folder=None,*,strict=True):
    path=Path(path).resolve(strict=True)
    source=Path(folder) if folder else path.parent/"scouting-evidence"
    with closing(connect(path)) as c:
        install(c,path)
        before=dict(c.execute("SELECT match_id,revision_sha FROM video_active"))
        changes={}
        invalid={}
        for receipt in sorted(source.glob("*/refresh.json")):
            if not receipt.parent.name.isdigit():
                continue
            mid=int(receipt.parent.name)
            # Backfill is deliberately one-way. Replacement of an active
            # analysis uses the verified, explicit per-fixture worker path.
            if mid in before:
                continue
            try:
                run=archived(path.parent,context(c,mid),receipt.parent)
                stage(c,path.parent,run)
                changes[mid]=run.revision
            except (KeyError,ValueError,OSError) as exc:
                if strict:
                    raise
                invalid[mid]=str(exc)
        def unchanged(conn):
            active=dict(conn.execute("SELECT match_id,revision_sha FROM video_active"))
            if any(mid in active for mid in changes):
                raise Conflict("Another worker activated a report during the import")
        result=_publish(c,changes,guard=unchanged)
        return dict(**result,imported=len(changes),invalid=invalid)


if __name__=="__main__":
    from argparse import ArgumentParser
    parser=ArgumentParser(description="Index verified private evidence into an installed Studio database")
    parser.add_argument("--db",required=True,type=Path)
    parser.add_argument("--reports",type=Path)
    args=parser.parse_args()
    print(canonical(import_reports(args.db,args.reports)))
