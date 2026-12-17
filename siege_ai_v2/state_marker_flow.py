"""Follow isolated moving radar markers out of a measured track in either direction."""
import numpy as np
from .continuous_replay import shots
from .path_completion import gaps
from .state_motion import table,METRES
from .state_tracklets import nearby


def dots(r,s):
    r=np.asarray(r).reshape(-1,5)
    valid=(r[:,2+s]>=200)&(r[:,3-s]<42)&(r[:,4]<55)
    valid&=(r[:,0]>=12)&(r[:,0]<=211)&(r[:,1]>=8)&(r[:,1]<=119)
    return r[valid,:2]*METRES,r[valid,2+s]


def walk(pos,scans,j,edge,stop,step):
    # The anchor must be backed by both a direct track and a distinct raw dot.
    if not 0<=edge<len(pos):return {}
    s=j//11
    p=pos[edge,j,:2]
    base,_=scans[edge][s]
    close=base[np.linalg.norm(base-p,axis=1)<1.25]
    if len(close)!=1:return {}
    if pos[edge,j,2] not in (1,3,4):
        # A predicted endpoint alone cannot seed a new track. Follow the raw
        # marker back to a real observation through the forecast interval.
        last=close[0]
        for offset in range(1,20):
            h=edge-step*offset
            if not 0<=h<len(pos) or pos[h,j,2]==7:return {}
            pts,_=scans[h][s]
            close=pts[np.linalg.norm(pts-pos[h,j,:2],axis=1)<1.6]
            if len(close)!=1 or np.linalg.norm(close[0]-last)>2.1:return {}
            last=close[0]
            if pos[h,j,2] in (1,3,4):break
        else:return {}
    t=edge
    velocity=np.zeros(2)
    if 0<=edge-step<len(pos) and pos[edge-step,j,2] in (1,3,4):
        velocity=p-pos[edge-step,j,:2]
    matches={}
    for i in range(edge+step,stop,step):
        dt=abs(i-t)
        if dt>3:break
        q,score=scans[i][s]
        if len(q)<4 or len(q)>14:continue
        predicted=p+dt*velocity
        d=np.linalg.norm(q-predicted,axis=1)
        best=d.argmin()
        if d[best]>1.45+.4*(dt-1) or np.linalg.norm(q[best]-p)>1.95*dt:continue
        if np.partition(d,1)[1]-d[best]<1.05:break
        target=q[best]
        mates=pos[i,s*11:s*11+11]
        if np.linalg.norm(mates[mates[:,2]!=7,:2]-target,axis=1).min(initial=99)<1.7:break
        velocity=.65*(target-p)/dt+.35*velocity
        matches[i]=(target,int(score[best]))
        t,p=i,target
    if len(matches)<5 or np.median([q for p,q in matches.values()])<232:return {}
    if len(matches)<.72*abs(t-edge):return {}
    if np.linalg.norm(np.ptp([p for p,q in matches.values()],axis=0))<2.2:return {}
    return {i:p for i,(p,q) in matches.items()}


def propose(fs,rows):
    for a,b in shots(fs):
        if b-a<6:continue
        pos=np.array([table(f)[:22] for f in fs[a:b]])
        pos[:,:,:2]*=METRES
        weak=pos[:,:,2]==7
        if not weak.any():continue
        scans=[[dots(r,s) for s in (0,1)] for r in rows[a:b]]
        offers=[]
        for j in np.flatnonzero(weak.any(0)).tolist():
            for l,r in gaps(0,b-a,lambda i:weak[i,j]):
                if r-l<5:continue
                if any(f.get('stop') or f.get('goal_region') or any(k==j for k,_ in f.get('motion30',[]))
                       for f in fs[a+max(0,l-1):a+r]):continue
                for edge,stop,step in ((l-1,r,1),(r,l-1,-1)):
                    hits=walk(pos,scans,j,edge,stop,step)
                    if hits:offers.append((j,l,r,edge,hits))
        xy=pos[:,:,:2].copy()
        used=set()
        for j,l,r,edge,hits in sorted(offers,key=lambda x:-len(x[-1])):
            if (j,l) in used:continue
            # Only the part from the direct anchor through the last hit earns
            # support. Ease the residual into the existing unknown path.
            u,v=min(edge,*hits),max(edge,*hits)
            ts=sorted([edge,*hits])
            points=[xy[edge,j] if t==edge else hits[t] for t in ts]
            trial=xy.copy()
            path=np.column_stack([np.interp(np.arange(u,v+1),ts,x) for x in zip(*points)])
            trial[u:v+1,j]=path
            if u>l:
                w=np.arange(l,u)
                trial[w,j]+=(trial[u,j]-xy[u,j])*np.maximum(0,1-(u-w)/min(12,u-l+1))[:,None]
            if v<r-1:
                w=np.arange(v+1,r)
                trial[w,j]+=(trial[v,j]-xy[v,j])*np.maximum(0,1-(w-v)/min(12,r-v))[:,None]
            lo,hi=max(l-1,0),min(r+1,len(xy))
            if np.linalg.norm(np.diff(trial[lo:hi,j],axis=0),axis=1).max()>2.4:continue
            if np.any(nearby(trial,j,lo,hi)<np.minimum(.75,nearby(xy,j,lo,hi))-1e-6):continue
            if any(np.linalg.norm(xy[t,j//11*11:j//11*11+11][~weak[t,j//11*11:j//11*11+11]]-p,
                                  axis=1).min(initial=99)<1.7 for t,p in hits.items()):continue
            used.add((j,l))
            weak[max(l,u):min(r,v+1),j]=False
            xy=trial
            yield j,a+l,(xy[l:r,j]/METRES).round(3).tolist(),a+edge,[a+i for i in sorted(hits)]
