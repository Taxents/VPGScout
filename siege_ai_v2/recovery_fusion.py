"""One-to-one convergence of two HUD readers on the same image.

Agreeing detectors do not count as independent observations. A disagreement over
the marker type can suppress the peak. The auxiliary net has no colour classes.
"""
from collections import Counter
import numpy as np
from scipy.spatial.distance import cdist
from .state_observations import pairs
from .state_geometry import METRES


def join(primary,auxiliary,stats):
    if any(row.ndim!=2 or row.shape[1]!=13 or row.dtype!=np.uint8 for row in (primary,auxiliary)):
        raise ValueError("unexpected marker format")
    a=primary[primary[:,2:5].max(1)>=135]
    b=auxiliary[auxiliary[:,2:5].max(1)>=115]
    spatial=cdist(a[:,:2]*METRES,b[:,:2]*METRES)
    merged=[]
    ia=set()
    ib=set()
    for i,j in pairs(spatial,1.35):
        ca=int(a[i,2:5].argmax())+2
        cb=int(b[j,2:5].argmax())+2
        qa,qb=int(a[i,ca]),int(b[j,cb])
        ia.add(i)
        ib.add(j)
        if ca!=cb:
            stats["contradictory"]+=1
            if max(qa,qb)<235 or abs(qa-qb)<70:continue
            p=a[i] if qa>qb else b[j]
        else:
            stats["agree"]+=1
            p=(a[i] if qa>=qb else b[j]).copy()
            if ca==2 and spatial[i,j]<.85:
                p[6:10]=a[i,6:10]
        merged.append(p)
    for k,data,used in (("primary",a,ia),("auxiliary",b,ib)):
        for i,p in enumerate(data):
            if i in used:continue
            kind=p[2:5].argmax()+2
            # A single weak reader is not sufficient for a ball candidate.
            if p[kind]<(218 if kind==4 else 175 if k=="primary" else 115):continue
            stats[k]+=1
            merged.append(p)
    if not merged:return np.empty((0,13),np.uint8)
    out=np.asarray(merged,np.uint8)
    rank=np.argsort(-out[:,2:5].max(1).astype(int),kind="stable")
    return out[rank[:56]]


def combine(primary,auxiliary,live,cuts):
    if len(primary)!=len(live) or len(auxiliary)!=len(live):
        raise ValueError("different sensor clock")
    stats=Counter()
    out=[join(a,b,stats) for a,b in zip(primary,auxiliary)]
    return out,dict(stats)
