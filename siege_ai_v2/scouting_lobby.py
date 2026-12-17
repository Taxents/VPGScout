"""Fixture-scoped lobby evidence. A roster observation cannot label a moving slot."""
from collections import Counter
import json
import math
from pathlib import Path


def sources(meta, folder):
    if meta.get("source_screen") and Path(folder).name=="scouting-intake":
        from .scouting_intake import source_key
        screen=meta["source_screen"]
        spec={k:screen[k] for k in ("mid","vod","start","duration","tags","teams","expected","fps","lineup")}
        path=Path(folder)/source_key(spec)/"lobby.json"
        if path.is_file():
            yield path
        return
    for vod in (meta.get("vod"),meta.get("peer_vod")):
        if vod and str(vod).isascii() and str(vod).isdigit():
            path=Path(folder)/f"pair-lobby-{vod}.json"
            if path.is_file():
                yield path


def evidence(meta, players, match, folder):
    result={}
    clubs={p["uid"]:p["club"] for p in players}
    for path in sources(meta,folder):
        data=json.loads(path.read_bytes())
        if path.name=="lobby.json":
            spec=data["spec"]
            if (spec["mid"]!=meta["id"] or spec["vod"]!=meta["vod"] or spec["start"]!=meta["start"]
                    or spec["teams"]!=[match["home_team"],match["away_team"]]
                    or spec["lineup"]!=sorted([p["uid"],p["club"]] for p in players)):
                raise ValueError("lobby binding changed")
            data=dict(spec,start=data["offset"],lobby=data["lobby"])
        elif data.get("mid")!=meta["id"] or path.name!=f"pair-lobby-{data.get('vod')}.json":
            continue
        lobby=data.get("lobby")
        if not isinstance(lobby,dict):
            continue
        side=lobby.get("side")
        if type(side)!=int or side not in (0,1):
            continue
        club=match[("home_team","away_team")[side]]
        counts=Counter(r.get("uid") for r in lobby["slots"])
        for row in lobby["slots"]:
            uid=row.get("uid")
            if type(uid)!=int or counts[uid]!=1 or clubs.get(uid)!=club:
                continue
            stamps=sorted({t for t in row.get("exact_times",[])
                          if type(t) in (float,int) and math.isfinite(t) and 0<=t<data["start"]})
            is_exact=len(stamps)>=2 and stamps[-1]-stamps[0]>=1 and row.get("exact_reads",0)>=2
            if not is_exact:
                pstamps=sorted({t for t in row.get("partial_times",[])
                                if type(t) in (float,int) and math.isfinite(t) and 0<=t<data["start"]})
                if not (row.get("match_mode")=="partial_unique" and len(pstamps)>=2
                        and pstamps[-1]-pstamps[0]>=1 and row.get("partial_reads",0)>=2):
                    continue
                stamps=pstamps
            record=dict(vod=str(data["vod"]),role=row["role"],
                timestamps=stamps,source=row.get("handle_source"),
                match_mode=row.get("match_mode","exact"))
            tags=row.get("tags",[])
            if (isinstance(tags,list) and len(tags)==1 and isinstance(tags[0],str)
                    and 3<=len(tags[0])<=40 and row.get("handle_source") in ("psn","xbox","origin","vpg")):
                from .lobby import key
                record["alias"]=key(tags[0])
            result.setdefault(uid,[]).append(record)
    return result
