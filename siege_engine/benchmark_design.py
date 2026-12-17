"""Replay all 17 exact design windows from validated presentation measurements.

The archived-report benchmark and the new detector replay have different
evidence. Keep both denominators and separate the diagnostic accounting from
the subset clearing the release gates. Never write to the source library.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import json

import numpy as np

from . import analysis
from .benchmark_scouting import LAB, audit
from .benchmark_sources import DB
from .scouting.archive_exposure import _digest
from .scouting.run import ALGORITHM,lineup
from .store import connect,context
from .tracking.revision import algorithm
from .tracking.timeline import Timeline,checksum
from .validation import recapture,bridge
from .vision.board import confirm_clubs
from .vision.name_reader import aliases,coalesce


# The selected recording, time base, roster and model inputs were fixed
# independently before the paired detector and event comparisons.
INDEX="de990b753c05b01cdadd481cce19b3f796fdbfa971c11d9a50429889277664d8"
VOTES="43c6b94b160b8630b89bdd279c3b9f1f80ee0efaa49a7738b14b0586f70eaa42"
FOUR="30c3de79522f99dddb8c74e1a1dfa72eaeb5bf470b88bdc3af251e2b141da6fe"
HELD="4505e18988e38ae7e25fd7764ddf325189acd86f2a49be807e66dade17c6c02f"
TRAIN="89438a5397274219093790099de199bb8f0916496dfa0aeddfead7a550368c98"
OFFLINE="95de3ca61750f5bd2afdb12ad2dbd8544b9a873f1f3e6b2cbc600a0b311e24c4"
OFFLINE10="3d247cbbd1f6e74015a1073a5b03fcc1d0ac043f93c7c9bc5fb5bc2186fec213"
LOCAL_ROSTER="a9739b3953f6768410da1c0097abbcdebec278e4d6454f3b8b5ec50ccbc6c5f7"
UNSEEN={"1654167","1654178","1658000","1664557"}
READERS=("teacher","original","pair","04_02","04_03")


def _file(path,expected):
    if checksum(path)!=expected:
        raise ValueError(f"Changed input {path.name}")
    return json.loads(path.read_bytes())


def _later_votes(inputs,prior,selector):
    results=_file(inputs/"model04_all01.json",FOUR)
    held=_file(inputs/"held04a.json",HELD)
    teacher=_file(inputs/"train_ready04a.json",TRAIN)
    if (results["first"]!=VOTES or results["study"]!=TRAIN or set(teacher["held_extra"])!=UNSEEN
            or results["fixtures"].keys()!=prior["fixtures"].keys()
            or [checksum(inputs/f"ascii37-{k}.pt") for k in ("04","03","02")]!=results["weights"]
            or [checksum(inputs/f"ascii37-plan{k}/192x32.engine") for k in ("04","03","02")]!=results["plans"]):
        raise ValueError("Mismatched paired OCR controls")
    bank={}
    for key,r in results["fixtures"].items():
        if (r["reserved"]!=(key in UNSEEN) or r["predictions"]["03_02"]!=prior["fixtures"][key]["provider02"]
                or r["reserved"] and r["predictions"]!=held["fixtures"][key]["predictions"]):
            raise ValueError("Mismatched paired OCR recording")
        bank[key]=r["predictions"][selector]
    return bank


def _votes(c,ctx,receipt,cap,results):
    mid=ctx["mid"]
    table,verified=aliases(c,ctx)
    decisions=sorted(c.execute("SELECT id,uid,withheld,previous FROM identity_holds WHERE fixture=?",(mid,)))
    handles=sorted(c.execute("""SELECT vpg_user_id,username,xbox,psn,origin,checked_utc FROM vod_gaming_handles
              WHERE vpg_user_id IN (SELECT vpg_user_id FROM player_matches WHERE match_id=? AND is_forfeit=0)""",
              (mid,)))
    held=c.execute("SELECT count(*) FROM video_suppressed WHERE fixture=?",(mid,)).fetchone()[0]
    if (held or receipt["withheld"] or receipt["table"]!=_digest([table,sorted(verified)])
            or receipt["roster_sha"]!=ctx["sha"] or receipt["decisions_sha"]!=_digest(decisions)
            or receipt["handles_sha"]!=_digest(handles)):
        raise ValueError("Unbound or withheld identity evidence")
    raw=bridge.readings(cap,results,{p[0] for p in ctx["roster"]})
    return coalesce([dict(tick=r.tick,x=r.x,y=r.y,uid=r.uid,q=r.q,kind=r.kind,votes=1,neural=True,
                          marker=int(cap.crops["marker"][r.index])) for r in raw])


def _offline(inputs,index,prior,reader,trt10=False):
    """Verify an independent, additive roster replay using the same real crops."""
    selector="03_02" if reader=="pair" else reader
    if selector not in ("03_02","04_02","04_03"):
        raise ValueError("An offline roster requires a registered two-reader result")
    root=inputs/"offline-roster01"
    proof=_file(root/"receipt.json",LOCAL_ROSTER)
    newer=(_file(inputs/"offline_votes10a.json",OFFLINE10) if trt10
           else _file(inputs/"offline_votes01.json",OFFLINE))
    suffix="-trt10" if trt10 else ""
    plans=[checksum(inputs/f"ascii37-plan{k}{suffix}/192x32.engine") for k in ("04","03","02")]
    original=_file(inputs/"model04_all01.json",FOUR)
    _later_votes(inputs,prior,selector)
    fixtures=newer["fixtures"]
    if (newer["inputs"]!=INDEX or newer["receipt"]!=LOCAL_ROSTER or newer["reference"]!=FOUR
            or newer["database"]!=proof["output"] or proof["input"]!=index["tables"]["provider02"]
            or fixtures.keys()!=index["fixtures"].keys() or proof["tables"].keys()!=fixtures.keys()
            or newer["weights"]!=original["weights"] or newer["plans"]!=plans
            or newer["suffix"]!=suffix or any(row["reserved"]!=(key in UNSEEN) for key,row in fixtures.items())):
        raise ValueError("Unbound offline name proposals")
    bank={k:v["predictions"][selector] for k,v in fixtures.items()}
    return bank,proof["tables"],root/"vpg_intelligence.sqlite",proof["output"]


def _clubs(obs,ctx):
    """Repeat the production fixture-form check on previously untagged sources."""
    from siege_ai_v2.scouting_sources import fixture_tags,match_tags
    board=obs.meta["board"]
    if board.get("teams_match"):
        return
    with closing(connect(DB,read_only=True)) as db:
        if context(db,ctx["mid"])["sha"]!=ctx["sha"]:
            raise ValueError("Changed lineup in source catalog")
    forms=match_tags(ctx["teams"],forms=fixture_tags(DB,ctx["mid"]))
    obs.meta["board"]=confirm_clubs(board,ctx["score"],forms=forms)


def run(name,*,reader="pair",check_clubs=False,offline_roster=False,offline_trt10=False,base=LAB):
    dest=base/name
    if not name or dest.resolve().parent!=base.resolve() or reader not in READERS:
        raise ValueError("Choose a fresh destination and reader")
    inputs=base/"names07"
    index=_file(inputs/"capture_spec17a.json",INDEX)
    votes=_file(inputs/"capture_dual17a.json",VOTES)
    fixtures=index["fixtures"]
    if (votes["receipts"]!=INDEX or index["previous"]!=votes["previous"] or len(fixtures)!=17
            or fixtures.keys()!=votes["fixtures"].keys() or "1658021" in fixtures):
        raise ValueError("The fixed evaluation set has changed")
    provider="publishing" if reader in ("teacher","original") else "provider02"
    if offline_roster or offline_trt10:
        proposals,receipts,db,db_sha=_offline(inputs,index,votes,reader,offline_trt10)
    else:
        proposals=(_later_votes(inputs,votes,reader) if reader.startswith("04_") else
                   {k:v[provider] for k,v in votes["fixtures"].items()})
        receipts={k:v["tables"][provider] for k,v in fixtures.items()}
        db=base/provider/"vpg_intelligence.sqlite"
        db_sha=index["tables"][provider]
    wal=db.with_name(db.name+"-wal")
    if checksum(db)!=db_sha or (wal.exists() and wal.stat().st_size):
        raise ValueError("Changed provider input")
    dest.mkdir()
    analysis.initialize(None)
    version=algorithm()
    times,totals=Counter(),Counter()
    expected,rows,runs={},[],[]
    with closing(connect(db,read_only=True)) as c:
        for key,row in sorted(fixtures.items()):
            mid=int(key)
            ctx=context(c,mid)
            expected[mid]={uid:r["role"] for uid,r in lineup(ctx,0).items()}
            cap=recapture.load(base/"archive10"/key,ctx,inputs/"archive-capture-specs01.json",
                               manifest_sha=index["manifest"],receipt_sha=row["receipt"])
            rec=cap.receipt
            if any(row[k]!=rec[p] for k,p in [("observations","measurements_sha"),("source","source_sha"),
                      ("clock","clock_sha"),("ocr","ocr_sha"),("board","board_qualified")]):
                raise ValueError("Changed measurement receipt")
            obs=cap.observations
            if reader!="teacher":
                obs.reads=_votes(c,ctx,receipts[key],cap,proposals[key])
                obs.meta["ocr_reads"]=len(obs.reads)
            if check_clubs:
                _clubs(obs,ctx)
            del cap
            result,details=analysis.reconstruct(dest,ctx,obs,"twitch_vod",rec["spec"]["vod"],
                                                rec["source_sha"],rec["spec"]["manifest_sha"])
            runs.append(result)
            path=dest/result.header[15]
            tr=Timeline.load(path,result.header[16])
            stats=tr.summary()
            if (stats!=details["quality"] or stats["player_jumps"] or stats["ball_jumps"]
                    or not np.array_equal(obs.live,tr.live) or path.stat().st_size>3.5*(1<<20)):
                raise AssertionError(f"Timeline regression on {mid}")
            times.update(details["solver_stages"])
            totals.update({k:v for k,v in stats.items() if isinstance(v,int) and k not in ("match_id","longest")})
            totals.update(eligible=int(result.published),reads=len(obs.reads),bytes=path.stat().st_size,
                          boards=int(obs.meta["board"]["qualified"]))
            rows.append(dict(mid=mid,receipt=row["receipt"],reads=len(obs.reads),source=rec["source_sha"],
                        eligible=result.published,timeline=result.header[15],timeline_sha=result.header[16],
                        board=obs.meta["board"]["qualified"],size=path.stat().st_size,**details))
            with (dest/f"{mid}.json").open("x",encoding="utf-8") as f:
                json.dump(vars(result),f,separators=(",",":"))
            print(mid,stats["supported"],stats["live"],len(obs.reads),len(result.credits),details["issues"],flush=True)
    full=audit(runs,expected=expected)
    if (full["fixtures"],full["accounts"],full["gk_appearances"])!=(17,232,34):
        raise ValueError("Incomplete fixed design cohort")
    if version!=algorithm.__wrapped__():
        raise ValueError("Tracking changed during the replay")
    allowed=[r for r in runs if r.published]
    result=dict(index=INDEX,votes=VOTES,algorithm=ALGORITHM,tracking=version,reader=reader,
                check_clubs=check_clubs,times=dict(times),totals=dict(totals),cohort=rows,
                experimental=full,eligible=audit(allowed) if allowed else None)
    subset=[r for r in runs if str(r.mid) in UNSEEN]
    result["ocr_holdout"]=audit(subset,expected={r.mid:expected[r.mid] for r in subset})
    if reader.startswith("04_"):
        result.update(model04=FOUR,training=TRAIN,reserved=HELD)
    if offline_roster or offline_trt10:
        result.update(offline_roster=LOCAL_ROSTER,offline_votes=OFFLINE10 if offline_trt10 else OFFLINE,
                      profile_cache=db_sha)
    with (dest/"result.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    print(dict(times),dict(totals))
    print({k:v for k,v in full.items() if isinstance(v,int)},full["opportunities"].get("shot"),
          full["control"]["unresolved_fraction"])
    return result


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--name",required=True)
    cli.add_argument("--reader",choices=READERS,default="pair")
    cli.add_argument("--check-clubs",action="store_true")
    cli.add_argument("--offline-roster",action="store_true",help="Re-score with verified stored handles")
    cli.add_argument("--offline-trt10",action="store_true",help="Use the same verified profiles with the 10.x plans")
    run(**vars(cli.parse_args()))
