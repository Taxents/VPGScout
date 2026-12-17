"""Second pass over pre-kickoff formation screens when the initial probe misses."""
import argparse
from contextlib import closing
import json
import sqlite3

from .baseline import LAB,read,save
from .lobby import positions,roster,resolve
from .lobby_scroll import sequence,samples
from .vpg_handles import lookup
from .auto_queue import vpg_get
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url


def scan(mid,vod,start,seconds=180):
    if not vod.isascii() or not vod.isdigit() or not 12<=seconds<=300:
        raise ValueError("invalid lobby source")
    target=LAB/f"pair-lobby-{vod}.json"
    if target.exists():
        saved=json.loads(target.read_bytes())
        if saved["mid"]!=mid or saved["vod"]!=vod or saved["start"]!=start:
            raise ValueError("different source")
        if saved.get("lobby"):
            return "existing"
    guard()
    with closing(read()) as src,closing(sqlite3.connect(":memory:")) as db:
        src.backup(db)
        clubs=tuple(db.execute("SELECT home_team,away_team FROM fixtures WHERE match_id=?",(mid,)).fetchone())
        players=roster(db,mid,clubs)
        if len(players)!=22:
            raise ValueError("incomplete lineup")
        url,_=resolve_twitch_hls_url(vod,prefer_height=720)
        handles=None
        examined=0
        for t in range(start-12,max(start-seconds-1,-1),-12):
            guard()
            hits=[]
            for stamp,frame in sequence(url,t,12,fps=1):
                examined+=1
                if positions(frame):
                    hits.append(stamp)
            print(t,len(hits),"formation frames",flush=True)
            if len(hits)<2:
                continue
            offset=int(hits[0])
            votes=samples(sequence(url,offset,min(12,start-offset)),guard,seconds=2)
            if len(votes)<2:
                continue
            if handles is None:
                handles=lookup(db,players,vpg_get,guard,budget_s=24)
            lobby=resolve(votes,players,handles)
            if lobby:
                lobby.update(method="extended-scroll",durations=[2]*len(votes))
                save(target,dict(mid=mid,vod=vod,start=start,lobby=lobby))
                return "recovered"
    return f"unresolved after {examined} observations"


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("fixture",type=int)
    parser.add_argument("vod")
    parser.add_argument("kickoff",type=int)
    args=parser.parse_args()
    print(scan(args.fixture,args.vod,args.kickoff))
