"""Two simultaneous Clubs views. Keep numerical point evidence only."""
from contextlib import closing
import json,subprocess
import cv2,numpy as np
from .baseline import read,save,LAB
from .lobby import roster
from .view_pair import verify,paired_time
from .hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe
from .gpu_bench import guard

SOURCES=('2953157619-860','2953135352-2300')
STARTS=(1580,1696,2040,2212)
FPS=6
DURATION=32


def pair():
    sources=[json.loads((LAB/f'archive-{k}.json').read_text()) for k in SOURCES]
    views=[(s,json.loads((LAB/('pair-lobby-'+s['vod']+'.json')).read_text())) for s in sources]
    with closing(read()) as db:
        fixture=dict(db.execute('select * from fixtures where match_id=?',(sources[0]['mid'],)).fetchone())
        players=roster(db,fixture['match_id'],[fixture['home_team'],fixture['away_team']])
    return verify(fixture,players,views)


from .pair_observations import capture,peaks

def run():
    guard()
    cv2.setNumThreads(1)
    info=pair()
    save(LAB/'pair-clock.json',info)
    for view in info['views']:
        url,_=resolve_twitch_hls_url(view['vod'],prefer_height=720)
        for start in STARTS:
            t=paired_time(info['periods'],start)
            if t is None:raise ValueError(f'No paired time at {start}')
            offset=start if view==info['views'][0] else round(t,3)
            rows=capture(url,offset)
            save(LAB/f"pair-peaks-{view['vod']}-{start}.json",
                 dict(mid=info['mid'],vod=view['vod'],offset=offset,fps=FPS,rows=rows))
            print(view['vod'],offset,len(rows),flush=True)


if __name__=='__main__':run()

