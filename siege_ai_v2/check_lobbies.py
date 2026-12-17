"""Public VPG lobby tests on a temporary database. Keep only the matching evidence."""
from contextlib import closing
import sqlite3,time
from .baseline import LAB,read,save
from . import lobby,vpg_handles
from .auto_queue import vpg_get
from .check_openings import CASES,VOD
from .hls_streamer import resolve_twitch_hls_url
from .gpu_bench import guard


def check(prefix=''):
    guard()
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    with closing(read()) as src,closing(sqlite3.connect(':memory:')) as cache:
        vpg_handles.install(cache)
        reports=[]
        for mid,start,clubs,tags in reversed(CASES):
            guard()
            players=lobby.roster(src,mid,clubs)
            if len(players)!=22:raise ValueError('Missing fixture participants')
            requests=[]
            def fetch(path,timeout):
                requests.append(1)
                return vpg_get(path,timeout=timeout)
            def handles():
                return vpg_handles.lookup(cache,players,fetch,guard)
            t=time.perf_counter()
            result=lobby.probe(url,start,players,guard,handles)
            wall=time.perf_counter()-t
            if not result:raise ValueError(f'No lobby for fixture {mid}')
            exact=[s for s in result['slots'] if s['uid']]
            ids={p['uid'] for p in players if p['side']==result['side']}
            if len({s['uid'] for s in exact})!=len(exact) or any(s['uid'] not in ids for s in exact):
                raise ValueError('Conflicting slot assignment')
            before=len(requests)
            handles()
            report=dict(match_id=mid,clubs=clubs,vod=VOD,offset=start,tags=tags,players=players,
                lobby=result,wall_s=round(wall,3),exact=len(exact),lookups=before,repeat_requests=len(requests)-before)
            reports.append(report)
            print(mid,result.get('method'),len(exact),before,len(requests)-before,round(wall,2),flush=True)
            print([(s['role'],s['tags'][:1],s['handle_source'],s['exact_reads']) for s in result['slots']],flush=True)
            if prefix:print([s['visual_candidate'] for s in result['slots'] if s.get('visual_candidate')])
            save(LAB/f'{prefix}handles-{mid}.json',report)
        save(LAB/(prefix+'lobby-checks.json'),[{k:v for k,v in r.items() if k not in ('players','lobby')} for r in reports])


if __name__=='__main__':
    import sys
    check('stroke-' if '--stroke' in sys.argv else '')

