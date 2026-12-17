"""Validate alignment on subsequent passages and write a source-linked comparison."""
from pathlib import Path
import json
from .check_pair_motion import pair,STARTS,FPS,DURATION
from .pair_registration import registration,ball_runs
from .view_pair import paired_time
from .baseline import LAB,save


def review():
    info=pair()
    info['fps']=FPS
    fixed=None
    windows=[]
    for start in STARTS:
        segments=[]
        for j,view in enumerate(info['views']):
            block=json.loads((LAB/f"pair-peaks-{view['vod']}-{start}.json").read_text())
            t=paired_time(info['periods'],start) if j else start
            if (block['mid']!=info['mid'] or block['vod']!=view['vod'] or t is None or
                abs(block['offset']-t)>.001 or block['fps']!=FPS or len(block['rows'])!=FPS*DURATION):
                raise ValueError('Different source or sample schedule')
            segments.append(block['rows'])
        a,b=segments
        result=registration(a,b,fixed)
        fixed=result['shift']
        result.update(start=start,alternate=paired_time(info['periods'],start),
                      ball=ball_runs(a,b,fixed),wrong_ball=sum(map(len,ball_runs(a[:-9],b[9:],fixed))))
        windows.append(result)
        print(start,result['paired'],result['mistimed'],len(result['ball']),sum(map(len,result['ball'])),result['wrong_ball'])
    info['windows']=windows
    save(LAB/'pair-review.json',info)
    from .pair_worker import render,lobby_evidence
    from .lobby import roster
    from .baseline import read
    from contextlib import closing
    with closing(read()) as db:
        players=roster(db,info['mid'],[info['revision'][k] for k in ('home_team','away_team')])
    cards=[(None,json.loads((LAB/('pair-lobby-'+v['vod']+'.json')).read_text())) for v in info['views']]
    info['lobbies']=lobby_evidence(cards,players)
    render(info,LAB/'pair-review.html')


if __name__=='__main__':review()

