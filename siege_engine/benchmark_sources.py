"""Screen independent complete 11v11 fixtures for the private endurance test.

Select one match per public VOD before looking at any detections. Preserve
the failed probes and real timings. Never save signed requests or pixels.
"""
from argparse import ArgumentParser
from contextlib import closing
from collections import Counter
import json
from pathlib import Path
import time

from .media.locator import Locator
from .store import connect,context


ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT/"siege-studio/validation/engine-v3-20261214"
DB=LAB.parent/"attribution-20261214/automatic/data/vpg_intelligence.sqlite"


def sources(db=DB):
    sql=(ROOT/"siege-studio/src/scouting_sources.sql").read_text(encoding="utf-8")
    saved={}
    for path in sorted((db.parent/"scouting-intake").glob("*/source.json")):
        record=json.loads(path.read_bytes())
        saved[record["mid"],record["vod"]]=record
    with closing(connect(db,read_only=True)) as c:
        ids=c.execute("""SELECT json_group_array(match_id) FROM fixtures
               WHERE match_id<>1658021 AND date(kickoff_utc)<='2026-12-14'
               AND NOT EXISTS(SELECT 1 FROM scouting_exclusions e WHERE e.match_id=fixtures.match_id)
               """).fetchone()[0]
        rows=[]
        for mid,home,away,vod,length,channel,offset,kind in c.execute(sql,(ids,)):
            if not vod or length-max(0,offset)<480:
                continue
            try:
                ctx=context(c,mid)
            except ValueError:
                continue
            if len(ctx["roster"])!=22:
                continue
            rows.append(dict(mid=mid,vod=vod,teams=[home,away],channel=channel,kind=kind,
                             length=length,estimate=max(0,offset),date=ctx["date"],
                             known=(mid,vod) in saved,roster=ctx["sha"]))
    return rows


def choose(rows):
    """Prefer a complete interval over a truncated start. No quality metrics enter selection."""
    def priority(r):
        length,offset=r["length"],r["estimate"]
        return (not r["known"],length-offset<1080,offset==0,
                r["kind"]!="CLUB", -int(r["vod"]),r["mid"])
    used,matches=set(),set()
    picked=[]
    for row in sorted(rows,key=priority):
        if row["vod"] not in used and row["mid"] not in matches:
            used.add(row["vod"])
            matches.add(row["mid"])
            picked.append(row)
    return picked


def screen(row,pulse):
    from siege_ai_v2 import scouting_sources as source
    locator=Locator(row["vod"],pulse)
    begin=time.monotonic()
    try:
        pulse()
        if row["known"]:
            match=source.saved(DB,row["mid"],vod=row["vod"])
            if not match:
                raise source.SourceRequired("Stored range failed revalidation")
        else:
            match=locator.resolve(DB,row["mid"])
        vod,start,seconds,tags=match
        if vod!=row["vod"] or start<0 or not 480<=seconds<=1800:
            raise source.SourceRequired("Invalid range")
        result=dict(state="located",start=start,duration=seconds,tags=tags)
    except InterruptedError:
        raise
    except (OSError,ValueError,RuntimeError,EOFError) as exc:
        result=dict(state=type(exc).__name__)
    finally:
        locator.pieces.clear()
    return dict(**row,**result,readings=len(locator.readings),
                decoded_boards=sum(v is not None for v in locator.readings.values()),
                transferred=locator.pieces.transferred,elapsed=round(time.monotonic()-begin,3))


def run(name,*,limit=38,offset=0):
    from siege_ai_v2.scouting_name_scan import guard
    import cv2
    cv2.setNumThreads(1)
    output=LAB/name
    if output.resolve().parent!=LAB or not 1<=limit<=70 or offset<0:
        raise ValueError("Choose a new private destination and at most 70 recordings")
    guard()
    output.mkdir()
    deck=choose(sources())[offset:offset+limit]
    (output/"selected.json").write_text(json.dumps(deck,indent=2),encoding="utf-8")
    started=time.monotonic()
    rows=[]
    next_check=0
    def pulse():
        nonlocal next_check
        if time.monotonic()>=next_check:
            guard()
            next_check=time.monotonic()+.35
    with (output/"sources.jsonl").open("x",encoding="utf-8") as log:
        for item in deck:
            r=screen(item,pulse)
            rows.append(r)
            print(json.dumps(r),file=log,flush=True)
            print(r["mid"],r["vod"],r["state"],r["known"],r["readings"],r["elapsed"],flush=True)
    result=dict(counts=dict(Counter(r["state"] for r in rows)),known=sum(r["known"] for r in rows),
                seconds=round(time.monotonic()-started,3),bytes=sum(r["transferred"] for r in rows))
    (output/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(result,flush=True)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--name",required=True)
    cli.add_argument("--limit",type=int,default=38)
    cli.add_argument("--offset",type=int,default=0)
    run(**vars(cli.parse_args()))
