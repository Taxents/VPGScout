"""Fit a shot hitting the back net and rebounding toward the pitch.

A later score change establishes the scoring end. Require a second visible
ball path in the goal while the general detector follows a false return.
Altitude and the instant of net contact remain model estimates.
"""
import numpy as np
from .state_geometry import Pose, METRES, ORIGIN


def rays(fs,a,b,side,model,peaks):
    if len(peaks)!=5*(b-a)+1:return
    poses=np.array([f['camera_pose'] for f in fs[a:b+1]])
    samples=[]
    for i,group in enumerate(peaks):
        j=min(i//5,b-a-1)
        p=poses[j]+(poses[j+1]-poses[j])*(i/5-j)
        cam=Pose(p[:2],p[2],model['lens'],model['ratio'],p[3])
        options=[]
        for u,v,q in group:
            if not (.29<=q<=1 and 0<u<960 and 0<v<540):continue
            g=cam.ground([u,v])
            vec=(cam.centre[:2]-g)/cam.centre[2]
            # Reflect the left goal to use one local coordinate convention.
            g[0]=(g[0]-(105 if side==1 else 0))*side
            vec[0]*=side
            if -1.5<=g[0]<=4 and 23<g[1]<39:
                options.append((q,g,vec))
        if not options:continue
        q,g,vec=max(options,key=lambda x:x[0])
        samples.append((i,q,g,vec))
    return samples


def fit(fs,a,b,side,model,peaks):
    if not 5<=b-a<=9 or side not in (-1,1):return
    rows=rays(fs,a,b,side,model,peaks)
    n=5*(b-a)
    if not rows or len(rows)<.38*n:return
    t=np.array([r[0] for r in rows])
    g=np.array([r[2] for r in rows])
    v=np.array([r[3] for r in rows])
    confidence=np.array([r[1] for r in rows])
    if t[0]!=0 or t[-1]!=n or np.diff(t).max()>10:return
    if min(confidence[0],confidence[-1])<.75:return
    peak=int(g[:,0].argmax())
    if not 4<=t[peak]<=n*.5 or g[peak,0]<1.9:return
    behind=g[:,0]>1.45
    if behind.sum()<5 or sum(behind&(confidence>.5))<2 or g[-1,0]>.6:return
    if any((g[:,0]<-1.3)&(t>3)&(t<n-5)):return
    anchors=(np.array([fs[a]['ball'][:2],fs[b]['ball'][:2]])-ORIGIN)*METRES
    anchors[:,0]=(anchors[:,0]-(105 if side==1 else 0))*side
    if not -2.6<=anchors[0,0]<=.4 or abs(anchors[1,0])>1.3:return
    height=(anchors[0,1]-g[0,1])/v[0,1]
    if not .25<height<2.4 or abs(anchors[1,1]-g[-1,1])>1.2:return
    # Piecewise linear horizontal velocity with one net impulse. Allow
    # vertical energy loss to vary, regularising gravity after net contact.
    best=None
    for hit in range(max(4,t[peak]-3),min(n//2,t[peak]+3)+1):
        times=np.arange(n+1)
        u=np.minimum(1,times/hit)
        w=np.maximum(0,(times-hit)/(n-hit))
        basis=u-w
        base=(1-u[:,None])*anchors[0]+w[:,None]*anchors[1]
        # A sliding ball can remain in contact with the mesh for part of
        # its descent. Compare a supported descent with free flight.
        from itertools import product
        for z_hit,accel in product(np.arange(.15,2.4,.05),(0,4.9,9.8)):
            z=height*(1-u)+basis*z_hit+.5*accel*np.maximum(times-hit,0)*(n-times)/900
            observed=g+v*z[t,None]
            weights=.3+confidence
            center=((basis[t]*weights)[:,None]*(observed-base[t])).sum(0)/(basis[t]**2@weights)
            center[0]=np.clip(center[0],1.2,2.55)
            if not 30.34<=center[1]<=37.66:continue
            xy=base+basis[:,None]*center
            if np.linalg.norm(np.diff(xy,axis=0),axis=1).max()>1.35:continue
            if abs(z_hit-height)>.95:continue
            err=np.linalg.norm(xy[t]-observed,axis=1)
            score=np.average(np.minimum(err,2)**2,weights=weights)+.18*(height-z_hit)**2+.03*(1-accel/9.8)
            if best is None or score<best[0]:best=(score,xy,z,hit,err)
    if best is None:return
    score,xy,z,hit,err=best
    if np.median(err)>.85 or np.quantile(err,.9)>1.65:return
    xy[:,0]=xy[:,0]*side+(105 if side==1 else 0)
    out=np.column_stack([xy/METRES+ORIGIN,z])
    return out.round(4).tolist(),hit,round(float(np.median(err)),4)


def recover(fs,rows,model,stats):
    goals={(c[2],c[3],c[0]) for f in fs if (c:=f.get('goal_context'))}
    for a,side,tick in sorted(goals):
        if fs[a]['ball'][2] not in (1,3,4):continue
        line=208 if side==1 else 14
        locks=[i for i in range(a+1,min(a+9,len(fs))) if fs[i]['live'] and fs[i]['ball'][2]==4
               and (line-fs[i]['ball'][0])*side*METRES[0]>5]
        if len(locks)<2:continue
        b=next((i for i in range(locks[-1]+1,min(a+10,len(fs))) if fs[i]['live']
                and fs[i]['ball'][2]==4 and abs(fs[i]['ball'][0]-line)*METRES[0]<1.3),None)
        if b is None or b>tick:continue
        if any(not f['live'] or f['cut'] or f.get('stop') or not f.get('camera_pose') or f.get('flight3d')
               or '22' in f.get('reconstruction',{}) or '22' in f.get('two_sided',{})
               or 'contact_motion' in f for f in fs[a:b+1]):continue
        if any(f['ball'][2] not in (2,4,5,7) for f in fs[a+1:b]):continue
        peaks=[r[1] for r in rows[5*a+2:5*b+3]]
        result=fit(fs,a,b,side,model,peaks)
        if not result:continue
        path,hit,error=result
        fs[a]['net_fit']=dict(end=b,side=side,tick=tick,peaks=peaks,hit=hit,error=error,
                              model={k:model[k] for k in ('lens','ratio')})
        for i in range(a,b+1):
            f=fs[i]
            k=(i-a)*5
            f['flight3d']=dict(z=path[k][2],anchors=[a,b],net=True)
            if i<b:
                f['flight3d']['samples']=path[k+1:k+5]
                if 'motion30' in f:f['motion30']=[pair for pair in f['motion30'] if pair[0]!=22]
            if a<i<b:
                f.setdefault('reconstruction',{})['22']=dict(method='net',previous=f['ball'],
                                                             anchors=[[a,22],[b,22]])
                f['supports']['ball']=[a,b]
                f['ball']=[*path[k][:2],6]
                stats['net_rebound']+=1


def verify(fs,a,b):
    proof=fs[a]['net_fit']
    side=proof['side']
    assert proof['end']==b and any(f.get('goal_context',[None]*4)[2:4]==[a,side] and
        f['goal_context'][0]==proof['tick'] for f in fs[a:a+61])
    assert not any(f['cut'] or f.get('stop') for f in fs[a:b+1])
    path,hit,error=fit(fs,a,b,side,proof['model'],proof['peaks'])
    assert (hit,error)==(proof['hit'],proof['error'])
    for i in range(a,b+1):
        f=fs[i]
        k=5*(i-a)
        assert f['flight3d']['z']==path[k][2] and f['flight3d']['net']
        if i<b:assert f['flight3d']['samples']==path[k+1:k+5]
        if a<i<b:assert f['ball']==[*path[k][:2],6]
