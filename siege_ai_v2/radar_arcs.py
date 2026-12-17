"""Identify coherent moving fragments among isolated ball peaks in radar space."""
from itertools import combinations
import numpy as np
from .pitch_first import METRES


def fragments(rows,live,cuts,known,*,triples=None):
    """Use only the original detector rows and anchors. No recursive support."""
    if len(rows)!=len(live) or len(known)!=len(live):raise ValueError('Unaligned radar')
    history=[]
    paths={}
    for i,(r,ok,p) in enumerate(zip(rows,live,known)):
        if not ok or i in cuts:history=[]
        if not ok:continue
        history=[v for v in history if i-v[0]<=10]
        if len(r)==0:continue
        dots=r[(r[:,2:4].max(axis=1)>=190)]
        candidates=r[(r[:,4]>=165)&(r[:,2:4].max(axis=1)<=12)]
        if p is not None:
            current=(i,np.asarray(p[:2])*METRES,255,True)
        elif len(candidates)==1 and len(dots)>=12:
            x,y,_,_,score=candidates[0,:5]
            if not (12<=x<=211 and 8<=y<=119):continue
            current=(i,np.array([x,y])*METRES,int(score),False)
        else:continue
        for a,b in combinations(history,2):
            if a[3] and b[3] and current[3]:continue
            u=b[0]-a[0]
            v=i-b[0]
            if max(u,v)>6 or max(a[2],b[2],current[2])<220:continue
            first=(b[1]-a[1])/u
            last=(current[1]-b[1])/v
            speeds=np.linalg.norm([first,last],axis=1)
            if speeds.min()<.45 or speeds.max()>5.5 or np.linalg.norm(first-last)>1.1:continue
            if np.linalg.norm(current[1]-a[1])<3 or first@last<=0:continue
            # Every intervening accepted observation must lie on the same path.
            if any(k> a[0] and q and np.linalg.norm(x-(a[1]+(current[1]-a[1])*(k-a[0])/(i-a[0])))>2
                   for k,x,_,q in history):continue
            if triples is not None:triples.add((a[0],b[0],i))
            for k,x,s,anchor in (a,b,current):
                if not anchor:paths[k]=[np.rint(x/METRES).astype(int).tolist(),s,[a[0],b[0],i]]
        history.append(current)
    return paths
