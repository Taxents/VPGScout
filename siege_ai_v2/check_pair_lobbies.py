"""Cross-check each perspective against the official participants on a private copy."""
import sqlite3
from contextlib import closing
from .baseline import read,save,LAB
from .lobby import roster,probe
from .vpg_handles import lookup
from .auto_queue import vpg_get
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url


def run(mid,views):
    with closing(read()) as src,closing(sqlite3.connect(':memory:')) as db:
        src.backup(db)
        clubs=tuple(db.execute("SELECT home_team,away_team FROM fixtures WHERE match_id=?",(mid,)).fetchone())
        players=roster(db,mid,clubs)
        if len(players)!=22:raise ValueError('Incomplete roster')
        for vod,start in views:
            guard()
            url,_=resolve_twitch_hls_url(vod,prefer_height=720)
            lobby=probe(url,start,players,progress=guard,load_handles=lambda:lookup(db,players,vpg_get,guard,budget_s=24))
            print(vod,str(lobby)[:280],flush=True)
            save(LAB/f'pair-lobby-{vod}.json',dict(mid=mid,vod=vod,start=start,lobby=lobby))


if __name__=='__main__':
    run(1664581,[('2953157619',1495),('2953135352',3001)])

