"""Recover visible radar inside short camera exclusions for anonymous playback only."""
from itertools import groupby
import numpy as np
from scipy.spatial.distance import cdist


def coherent(a,b):
    if min(len(a),len(b))<6:return False
    d=cdist(np.array(a)[:,:2],np.array(b)[:,:2])
    j=d.argmin(1)
    i=np.arange(len(a))
    return int(((d[i,j]<=4.2)&(d.argmin(0)[j]==i)).sum())>=5


def visible(rows,live,cuts):
    """No propagation of keys across camera cuts, unknown play or a missing radar."""
    from .solo_radar import select,chains
    if len(rows)!=len(live):raise ValueError('Different visibility timeline')
    result=[]
    cuts=set(cuts)
    key=-1
    for active,ids in groupby(range(len(live)),key=live.__getitem__):
        if active:continue
        interval=list(ids)
        lo,hi=interval[0],interval[-1]+1
        if lo==0 or hi==len(rows) or not 3<=hi-lo<=24:continue
        signals=[select(rows[i]) for i in range(lo-1,hi+1)]
        if any(not 6<=len(b)<=12 for a,b in signals):continue
        if sum(4<=len(a)<=13 for a,b in signals)<.7*len(signals):continue
        if not all(coherent(a[1],b[1]) for a,b in zip(signals,signals[1:])):continue
        # A frozen pause image can also contain a complete HUD.
        if len({tuple(sorted((x,y) for x,y,q in b)) for a,b in signals[1:-1]})<3:continue
        edges=sorted({lo,hi}|{i for i in cuts if lo<i<hi})
        for i,j in zip(edges,edges[1:]):
            if j-i<3:continue
            groups=[[[],[]] for _ in range(j-i)]
            for side in (0,1):
                for path in chains([s[side] for s in signals[i-lo+1:j-lo+1]]):
                    for t,(x,y,q) in path.items():groups[t][side].append([x,y,key,q])
                    key-=1
            if any(max(len(a),len(b))>11 or len(b)<5 for a,b in groups):continue
            result.append(dict(first=i,frames=groups))
    return result

