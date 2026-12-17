"""Reconstruct a stationary kickoff when a HUD reset coincides with release."""
from itertools import groupby
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import METRES
from .state_hud import point
from .state_players import slot
from .replay_motion import distance


def match(fs,a,b,flow,scans):
    if not (0<=a<b and b+4<=len(fs) and 6<=b-a<=36):return
    if not fs[a]['cut'] or not fs[b]['cut'] or len(scans)!=3:return
    if any(not fs[t]['live'] or (t not in (a,b) and fs[t]['cut']) for t in range(a,b+4)):return
    if any(f.get('camera_mode')!='kickoff' or distance(f['ball'],[111,64])>.55
           for f in fs[a:b]):return
    if fs[b]['ball'][2] not in (1,3,4) or distance(fs[b]['ball'],[111,64])>1.8:return
    if distance(fs[b+3]['ball'],[111,64])<3:return
    v=np.asarray(flow)
    if v.shape!=(5*(b-a),4) or not np.isfinite(v).all():return
    if v[:,2].min()<85 or v[:,3].max()>4 or np.linalg.norm(v[:,:2],axis=1).max()>1:return
    pos=np.array([[point(fs[t],j)[:2] for j in range(22)] for t in range(b-1,b+4)])
    if np.linalg.norm((pos[1]-pos[0])*METRES,axis=1).max()>1.4:return
    sign=np.sign(np.median(pos[1,:11,0])-111)
    if any((np.median(pos[1,s:s+11,0])-111)*sign*d<10 for s,d in [(0,1),(11,-1)]):return
    targets={}
    symbols={}
    for i,scan in enumerate(scans):
        if not all(12<=x<=210 and 9<=y<=119 and c in (0,1) and 245<=q<=255 for x,y,c,q in scan):return
        for s in (0,11):
            side=sign if s==0 else -sign
            # Infer which symbol belongs to each side from its occupied half.
            choices=[np.array([[x,y] for x,y,c,q in scan if c==k]).reshape(-1,2) for k in (0,1)]
            candidates=[k for k,p in enumerate(choices) if 10<=len(p)<=11 and (np.median(p[:,0])-111)*side>10]
            if len(candidates)!=1:return
            symbol=candidates[0]
            if symbols.setdefault(s,symbol)!=symbol:return
            pts=choices[symbol]
            cost=cdist(pos[i+2,s:s+11]*METRES,pts*METRES)
            js=cost.argmin(1)
            if len(set(js))<10 or (cost.min(1)<2.6).sum()<9:return
            for j,k in enumerate(js):
                if cost[j,k]>2.5 or np.delete(cost[:,k],j).min()<cost[j,k]+1.25:continue
                if np.delete(cost[j],k).min()<cost[j,k]+1.25:continue
                targets.setdefault(j+s,[]).append((i,pts[k]))
    result={}
    for j,hits in targets.items():
        if len(hits)!=3:continue
        samples=np.array([p for i,p in hits])
        # Allow one quantized step to overshoot, but bound total movement.
        steps=np.linalg.norm(np.diff(samples,axis=0)*METRES,axis=1)
        if steps.max()>2.05 or steps.mean()>1.5:continue
        if distance(samples[0],pos[1,j])>2.6:continue
        result[j]=samples[0].tolist()
    # A pitch track bracketing the reset takes priority near the edges
    # of the camera, where the radar may have a persistent offset.
    for j in range(22):
        pre=[point(f,j)[:2] for f in fs[a:b] if point(f,j)[2]==4]
        post=[point(f,j)[:2] for f in fs[b+1:b+4] if point(f,j)[2]==4]
        if len(pre)<3 or len(post)<2:continue
        centre=np.median(pre+post,axis=0)
        if max(distance(p,centre) for p in pre+post)<1.65:result[j]=centre.tolist()
    return result


def estimate(fs,a,b,j,xy):
    # Hold the earliest radar location for hidden players. For a slot
    # already seen before release, bridge only the remaining tail.
    t=b
    def weak(f):
        return point(f,j)[2]==7 or f.get('reconstruction',{}).get(str(j),{}).get('method')=='start_shape'
    while t>a and weak(fs[t-1]):t-=1
    end=b+int(weak(fs[b]))
    if t==end:return {}
    right=point(fs[end],j)[:2]
    if t>a:
        left=point(fs[t-1],j)[:2]
        if distance(left,xy)>3.2 or distance(left,right)>3.2:return {}
        path=np.linspace(left,right,end-t+2)[1:-1]
    else:
        path=np.tile(np.array(xy,float),(end-t,1))
        n=min(4,len(path))
        path[-n:]=np.linspace(xy,right,n+2)[1:-1]
    if np.linalg.norm(np.diff(np.vstack([path,right]),axis=0)*METRES,axis=1).max()>1.5:return {}
    return {i:p.round(3).tolist() for i,p in enumerate(path,t)}


def recover(fs,rows,peaks,stats):
    if peaks is None:return
    for setup,group in groupby(range(len(fs)),lambda i:fs[i].get('camera_mode')=='kickoff'):
        if not setup:continue
        ids=list(group)
        a,b=ids[0],ids[-1]+1
        if b+4>len(fs) or not fs[b]['cut']:continue
        flow=[row[0] for row in rows[5*a+3:5*b+3]]
        scans=[[[int(p[0]),int(p[1]),s,int(p[k])] for p in scan for s,k in enumerate((3,5))
                if p[k]>=245 and 12<=p[0]<=210 and 9<=p[1]<=119] for scan in peaks[b+1:b+4]]
        matched=match(fs,a,b,flow,scans)
        if not matched:continue
        for j,xy in matched.items():
            selected=estimate(fs,a,b,j,xy)
            if not selected:continue
            if any(k==j for t in range(max(a,min(selected)-1),max(selected)+1)
                   for k,_ in fs[t].get('motion30',[])):continue
            if any(distance(p,point(fs[t],k))<1.6 for t,p in selected.items()
                   for k in range(j//11*11,j//11*11+11) if k!=j):continue
            fs[a]['start_shape']=[b,flow,scans]
            anchors=list(range(b+1,b+4))
            for t,p in selected.items():
                f=fs[t]
                prev=slot(f,j)
                f.setdefault('reconstruction',{})[str(j)]=dict(method='start_shape',start=a,previous=prev[1:4])
                prev[1:4]=[*p,6]
                f['supports']['team' if j<11 else 'other'][str(prev[0])]=anchors
                stats['start_shape']+=1


def verify(fs,i,j,anchors,meta):
    a=meta['start']
    b,flow,scans=fs[a]['start_shape']
    assert meta['previous'][2]==7 and anchors==list(range(b+1,b+4))
    # The reset check uses the original positions on either side.
    before=list(fs)
    for t in (b-1,b):
        f=before[t]=fs[t].copy()
        for key in ('team','other'):f[key]=[p.copy() for p in f[key]]
        for k,r in f.get('reconstruction',{}).items():
            if r.get('method')=='start_shape':slot(f,int(k))[1:4]=r['previous']
    targets=match(before,a,b,flow,scans)
    assert targets and j in targets
    assert point(fs[i],j)==[*estimate(fs,a,b,j,targets[j])[i],6]
