"""Offline two-sided reconstruction. Learn the value of incoming and outgoing
velocity on contiguous observations, with the entire prediction block excluded.
"""
import numpy as np
from .state_geometry import METRES,ORIGIN
from .state_players import slot
from .continuous_replay import shots


def interpolate(a,b,incoming,outgoing,n):
    """Cubic Hermite minus the constant-velocity chord, in pitch metres."""
    u=np.arange(1,n,dtype=float)[:,None]/n
    chord=a+(b-a)*u
    v=(b-a)/n
    bend=n*u*(1-u)*((1-u)*(incoming-v)-u*(outgoing-v))
    return chord,bend


def learn(x,frames,ball,n):
    # Hide the entire gap, not just its midpoint. Only four flanking readings
    # enter the prediction. All hidden readings are reserved for scoring.
    data=x[:,22:23] if ball else x[:,:22]
    breaks=np.cumsum([not f['live'] or f['cut'] or (ball and f.get('stop',False)) for f in frames])
    a=np.arange(2,len(x)-n-2)
    if not len(a):return {},{}
    valid=(breaks[a-2]==breaks[a+n+2])&((a-2)//180==(a+n+2)//180)
    a=a[valid]
    if not len(a):return {},{}
    good=np.isfinite(data[:,:,0])
    finite=np.logical_and.reduce([good[a+k] for k in range(-2,n+3)])
    r,j=np.where(finite)
    stride=max(1,len(j)//10000)
    i,j=a[r[::stride]],j[::stride]
    if len(i)<120:return {},{}
    examples=data[i[:,None]+np.arange(-2,n+3),j[:,None]]
    ok=(np.linalg.norm(np.diff(examples,axis=1),axis=2).max(axis=1)<(6.7 if ball else 1.95))
    p=examples[ok]
    if len(p)<120:return {},{}
    folds=(i[ok]//180)%5
    start=p[:,2:3];finish=p[:,-3:-2]
    chord,bend=interpolate(start,finish,(start-p[:,:1])/2,(p[:,-1:]-finish)/2,n)
    truth=p[:,3:-3]
    fits={};base=[];new=[]
    for fold in range(5):
        test=folds==fold
        # Derive a regularized blending weight on the other time blocks.
        if (~test).sum()<90 or test.sum()<15:continue
        residual=truth[~test]-chord[~test]
        d=bend[~test]
        weight=float(np.clip((residual*d).sum()/((d*d).sum()+20),0,1))
        error=np.linalg.norm(residual-weight*d,axis=2)
        original=np.linalg.norm(residual,axis=2)
        if error.mean()>.99*original.mean() or np.quantile(error,.9)>np.quantile(original,.9):weight=0
        fits[fold]=weight
        base.extend(np.linalg.norm(truth[test]-chord[test],axis=2).ravel())
        new.extend(np.linalg.norm(truth[test]-chord[test]-weight*bend[test],axis=2).ravel())
    if not base:return {},{}
    def summary(v):
        return dict(median=float(np.median(v)),mean=float(np.mean(v)),p90=float(np.quantile(v,.9)),
                    within=float(np.mean(np.asarray(v)<=1.6)))
    return fits,dict(n=len(base),linear=summary(base),smoothed=summary(new))


def crowds(path,others):
    """Check closest approach between ticks too, including both seams."""
    relative=path[:,None]-others
    step=np.diff(relative,axis=0)
    start=relative[:-1]
    u=np.clip(-(start*step).sum(2)/np.maximum((step*step).sum(2),1e-10),0,1)
    return np.any(np.linalg.norm(start+u[:,:,None]*step,axis=2)<.65)


def smooth(frames,x,stats):
    report={}
    for ball in (False,True):
        kind='ball' if ball else 'players'
        report[kind]={}
        models={}
        for n in range(2,15):
            models[n],row=learn(x,frames,ball,n)
            if row:report[kind][n-1]=row
        for lo,hi in shots(frames,ball):
            for j in ([22] if ball else range(22)):
                observed=np.flatnonzero(np.isfinite(x[lo:hi,j,0]))+lo
                for a,b in zip(observed,observed[1:]):
                    a,b=int(a),int(b)
                    n=b-a
                    if n not in models or a<lo+2 or b>=hi-2:continue
                    w=models[n].get((a//180)%5,0.)
                    if w<=0:continue
                    near=x[[a-2,a-1,a,b,b+1,b+2],j]
                    if not np.isfinite(near).all():continue
                    if max(np.linalg.norm(np.diff(near[:3],axis=0),axis=1).max(),
                           np.linalg.norm(np.diff(near[3:],axis=0),axis=1).max())>(6.7 if ball else 1.95):continue
                    section=frames[a+1:b]
                    if ball and any(f.get('air_projection') or f.get('flight3d') or f.get('cross_flight')
                                    or f.get('restart') for f in section):continue
                    targets=[f['ball'] if ball else slot(f,j) for f in section]
                    offset=0 if ball else 1
                    if any(p[offset+2] not in (2,5) for p in targets):continue
                    side='other' if j>=11 else 'team'
                    if not ball and any(f.get('keeper_cue',[])[:2]==[side,j%11] for f in section):continue
                    if any(p[offset+2]==5 and (f['supports']['ball'] if ball else
                           f['supports'][side][str(p[0])])!=[a,b] for f,p in zip(section,targets)):continue
                    chord,bend=interpolate(near[2],near[3],(near[2]-near[0])/2,(near[-1]-near[3])/2,n)
                    prev=(np.array([p[offset:offset+2] for p in targets])-ORIGIN)*METRES
                    if np.linalg.norm(prev-chord,axis=1).max()>.02:continue
                    if np.linalg.norm(w*bend,axis=1).max()>(1.55 if ball else 1.25):continue
                    if np.linalg.norm(w*bend,axis=1).max()<.035:continue
                    proposal=chord+w*bend
                    if (np.any(proposal<[-.9,-1.25]) or np.any(proposal>[105.9,69.25]) or
                        np.linalg.norm(np.diff(np.vstack([near[2],proposal,near[3]]),axis=0),axis=1).max()>(7.38 if ball else 2.95)):continue
                    if not ball:
                        mates=[k for k in range(j//11*11,j//11*11+11) if k!=j]
                        others=(np.array([[slot(f,k)[1:3] for k in mates] for f in section])-ORIGIN)*METRES
                        if np.any(np.linalg.norm(others-proposal[:,None],axis=2)<.88):continue
                        group=(np.array([[slot(f,k)[1:3] for k in mates] for f in frames[a:b+1]])-ORIGIN)*METRES
                        if crowds(np.vstack([near[2],proposal,near[3]]),group):continue
                    for f,p,q in zip(section,targets,proposal):
                        f.setdefault('two_sided',{})[str(j)]=[a,b,round(w,6),*p[offset:offset+2]]
                        p[offset:offset+2]=(q/METRES+ORIGIN).round(3).tolist()
                        stats['smoothed_'+kind]+=1
    return report
