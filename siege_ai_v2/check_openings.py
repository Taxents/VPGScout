"""Check public opening excerpts against distinct lineups. No database or video writes."""
from contextlib import closing
import sqlite3

from .baseline import LAB,save,digest
from .classic_radar import WEIGHTS,LABELS
from .config import DEFAULT_DB_PATH
from .coverage import inspect_broadcast
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .lobby import probe,roster
from .lineup_tracking import make_report

VOD='2954983023'
CASES=[
    (1665009,2752,['Siege','ILL UPP eSports'],('SG','ILL')),
    (1658000,3776,['Mxtion Black ES','Siege'],('VPG','SG')),
    (1658021,4970,['ATLANTICO CF','Siege'],('ATL','SG')),
]


def check(url,mid,start,clubs,tags):
    with closing(sqlite3.connect(DEFAULT_DB_PATH.as_uri()+'?mode=ro',uri=True)) as c:
        people=roster(c,mid,clubs)
    if len(people)!=22:raise ValueError('Check fixture roster')
    lobby=probe(url,start,people,guard)
    guard()
    stream=stream_hls_slice_to_memory(url,start,38,target_fps=6,extract_audio=False,track_symbols=True)
    try:
        ing,coverage=inspect_broadcast(stream['frames'],6,VOD,*clubs,tags)
        live=ing.live_frame_mask
        symbols=stream['symbols']
        if symbols['error']:raise RuntimeError(symbols['error'])
        if symbols['rows'] and len(live)!=len(symbols['rows']):raise ValueError('unaligned masks')
        rows=[r if ok else [] for ok,r in zip(live,symbols['rows'])]
        rep=make_report(rows,6,lobby,people,start)
        info=dict(vod=VOD,match_id=mid,clubs=clubs,source_start=start,frames=len(live),live=sum(map(int,live)),
            scoreboard=coverage['scoreboard'],excluded=rep['excluded'] if rep else [],
            model=digest(WEIGHTS),lobby=lobby,opening=rep['opening_s'] if rep else None,
            slots=rep['slots'] if rep else [],players=people,scope='Opening only, unverified fixture')
        print(mid,info['opening'],info['live'],lobby and lobby['times'],flush=True)
        for s in info['slots']:
            person=next((p['name'] for p in people if p['uid']==s.get('uid')),None)
            print(s['role'],s['tags'][:1],person,LABELS[s.get('symbol',0)],s.get('clear'))
        save(LAB/f'opening-{mid}.json',info)
    finally:
        stream['frames'].close()


if __name__=='__main__':
    guard()
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    for case in CASES:
        guard()
        check(url,*case)
