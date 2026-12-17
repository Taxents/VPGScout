"""Cross-feed diagnostics independent of the primary detector's agreement score."""
from collections import Counter
import json
import numpy as np
from .check_noir_world import match,positions,LAB,save
from .check_full_opponent import source
from .view_pair import paired_time


def peer_period(k):
    pair=source()
    period=pair['periods'][k]
    with np.load(LAB/f'opponent-marks-{k}.npz') as raw:
        assert raw['source']=='2953135352' and abs(raw['time']-paired_time(pair['periods'],period['start']))<.001
        rows=np.split(raw['points'],raw['offsets'][1:-1])
    start=round((period['start']-1480)*6)
    return {start+i:[positions((int(x[0]),int(x[1])+3) for x in row if x[c]>=160) for c in (3,2)]
            for i,row in enumerate(rows) if paired_time(pair['periods'],period['start']+i/6) is not None}


def score(frames,peers):
    summary=[]
    for side,k in enumerate('ha'):
        stats=Counter()
        for i,groups in peers.items():
            if not frames[i]['vis']:continue
            g=groups[side]
            pts=np.array([p[1:3] for p in frames[i][k]]).reshape(-1,2)
            stats['live']+=1
            stats['emitted']+=len(pts)
            if not 5<=len(g)<=11:continue
            stats['test_frames']+=1
            stats['tested']+=len(pts)
            stats['peer']+=len(g)
            stats['matches']+=len(match(pts,g,1.6)[0])
            if len(g)==11:
                stats['complete_tested']+=len(pts)
                stats['complete_matches']+=len(match(pts,g,1.6)[0])
            if any(j not in peers or not 5<=len(peers[j][side])<=11 for j in (i-9,i+9)):continue
            stats['controlled']+=len(pts)
            for name,j in [('aligned',i),('earlier',i-9),('later',i+9)]:
                stats[name]+=len(match(pts,peers[j][side],1.6)[0])
        summary.append(stats)
    return summary


def check(folder):
    old=LAB/'continuity-noir-20261213T112535Z'
    result={}
    for k in (0,1):
        peers=peer_period(k)
        for tag,path in [('camera',old),('paired',folder)]:
            run=json.loads(next(path.glob('auto_1664581*/match_analysis.json')).read_text())
            assert run['source']==dict(url='https://www.twitch.tv/videos/2953157619',offset_s=1480,match_id=1664581)
            assert run['fps']==6 and len(run['frames'])==6085
            values=score(run['frames'],peers)
            result[f'{tag}_{k+1}']=values
            print(k+1,tag,*[dict(v) for v in values])
    save(folder/'broad-comparison.json',result)


if __name__=='__main__':
    import sys
    check(LAB/sys.argv[1])
