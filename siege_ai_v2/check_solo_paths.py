"""Mask strong radar samples and test the actual bridge against unseen centres."""
import json,numpy as np
from collections import defaultdict
from .baseline import LAB,save
from .solo_radar import build,distance


def fixture(compressed):
    folder=next((LAB/'opposing-integrated').glob('auto_1664581*'))
    d=json.loads((folder/'camera-control.json').read_bytes())
    source=np.load(LAB/('solo-compressed.npz' if compressed else 'solo-2953157619-1480.npz'))
    rows=np.split(source['points'],source['offsets'][1:-1])
    assert source['vod']=='2953157619' and int(source['start'])==d['offset']==1480
    assert int(source['hz'])==d['fps']==6 and len(rows)==6084 and d['match_id']==1664581
    return rows,d['live'][:len(rows)],d['cuts']


def check(compressed):
    rows,live,cuts=fixture(compressed)
    out=build(rows,live,cuts)
    paths=defaultdict(dict)
    for i,fr in enumerate(out['frames']):
        for side,group in enumerate(fr):
            assert len(group)<=11 and len(set(p[2] for p in group))==len(group)
            for x,y,k,q in group:paths[side,k][i]=[x,y,q]
    for path in paths.values():
        idx=sorted(path)
        assert idx==list(range(idx[0],idx[-1]+1)) and not set(cuts).intersection(idx[1:])
        assert all(live[i] for i in idx)
    stats={k:v for k,v in out.items() if k!='frames'}
    plans=defaultdict(list)
    masked=rows.copy()
    # Hide one player at a time in separated second-half windows.
    rng=np.random.default_rng(411)
    for i in range(3100,len(rows)-10,12):
        gap=int(rng.integers(1,7))
        pool=[]
        for side,group in enumerate(out['frames'][i]):
            for x,y,k,q in group:
                path=paths[side,k]
                if all(t in path and path[t][2]>=200 for t in range(i-3,i+gap+3)):
                    pool.append((side,path))
        if not pool:continue
        side,path=pool[int(rng.integers(len(pool)))]
        for t in range(i,i+gap):
            row=rows[t]
            masked[t]=row[(row[:,0]!=path[t][0])|(row[:,1]!=path[t][1])]
        plans[gap].append((i,side,path))
    rebuilt=build(masked,live,cuts)['frames']
    test={}
    for gap,examples in sorted(plans.items()):
        errors=[]
        wrong=0
        for i,side,path in examples:
            left=[p[2] for p in rebuilt[i-1][side] if p[:2]==path[i-1][:2]]
            if len(left)!=1:continue
            key=left[0]
            fills=[p for t in range(i,i+gap) for p in rebuilt[t][side] if p[2]==key and p[3]==0]
            if len(fills)!=gap:continue
            if not any(p[2]==key and p[:2]==path[i+gap][:2] for p in rebuilt[i+gap][side]):wrong+=1
            errors.append(max(distance(p,path[i+j]) for j,p in enumerate(fills)))
        test[gap]=dict(trials=len(examples),accepted=len(errors),wrong_return=wrong,
                       over_2m=sum(d>2 for d in errors),p95=round(float(np.percentile(errors,95)),3) if errors else None)
    stats['mask']=test
    save(LAB/('solo-mask-compressed.json' if compressed else 'solo-mask.json'),stats)
    print(stats)


if __name__=='__main__':
    import sys
    check('--compressed' in sys.argv)
