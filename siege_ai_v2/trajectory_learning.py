"""Fixture-specific short-horizon motion learned from contiguous sensor tracks.

Each prediction uses a model trained and validated outside its own time block.
The model sees only historical positions at inference. No names or team roles.
"""
import numpy as np
from .pitch_first import METRES


def fit(frames,key,stats):
    ball=key=="ball"
    times=[]
    sequences=[]
    # Remove all previous interpolation and all intervals with a broken track.
    active={}
    for t,f in enumerate(frames):
        if not f["live"] or f["cut"] or ball and f.get("stop"):
            active={}
        if not f["live"] or ball and f.get("stop"):continue
        row=([f[key]] if f[key] else []) if ball else f[key]
        fresh={}
        for p in row:
            if p[2 if ball else 3] not in (1,3,4):continue
            k=0 if ball else (p[0],p[4])
            path=active.get(k)
            if path is None:
                path=[]
                sequences.append(path)
                times.append(t)
            path.append(p[:2] if ball else p[1:3])
            fresh[k]=path
        active=fresh
    spans=[(t,np.asarray(row,dtype=float)*METRES) for t,row in zip(times,sequences) if len(row)>=5]
    if not spans:return {}
    models={}
    # Fit the 1-, 2- and 3-tick velocity components along each axis jointly.
    for horizon in range(1,7 if ball else 13):
        batches=[]
        for start,row in spans:
            n=len(row)-horizon-3
            if n<=0:continue
            for sign in (1,-1):
                a=row[::sign]
                base=a[3:3+n]
                x=np.stack([base-a[3-d:3-d+n] for d in (1,2,3)],axis=2)
                y=a[3+horizon:]-base
                index=np.arange(n)+start
                if sign==-1:index=index[::-1]
                batches.append((index,x,y))
        if not batches:break
        ticks,x,y=(np.concatenate(v) for v in zip(*batches))
        # Entire input and target windows must belong to one 30-second block.
        clean=(ticks//180==(ticks+horizon+3)//180)
        folds=(ticks//180)%4
        for hold in range(4):
            train=clean&(folds!=hold)&(folds!=(hold+1)%4)
            valid=clean&(folds==(hold+1)%4)
            if train.sum()<150 or valid.sum()<60:continue
            a=x[train].reshape(-1,3)
            b=y[train].reshape(-1)
            w=np.linalg.solve(a.T@a+np.eye(3)*10,a.T@b)
            predicted=x[valid]@w
            old=x[valid][:,:,0]*(2*(1-.5**horizon))
            err=np.linalg.norm(predicted-y[valid],axis=1)
            prior=np.linalg.norm(old-y[valid],axis=1)
            if (np.mean(np.minimum(err,5))>=.98*np.mean(np.minimum(prior,5))
                    or np.median(err)>1.6 or np.percentile(err,90)>(4 if ball else 3.2)):
                continue
            models[hold,horizon]=w
    stats[key+"_motion_models"]=len(models)
    return models


def forecast(points,t,a,models,ball):
    dt=abs(t-a)
    w=models.get(((t//180)%4,dt))
    if w is None:return
    history=[a-j*(1 if t>a else -1) for j in range(4)]
    if not all(j in points for j in history):return
    xy=np.array([points[j] for j in history])
    if np.max(np.linalg.norm(np.diff(xy,axis=0)*METRES,axis=1))>(4 if ball else 1.8):return
    delta=w@(xy[0]-xy[1:])
    if np.linalg.norm(delta*METRES)>(4 if ball else 1.6)*dt:return
    x,y=xy[0]+delta
    if 12<=x<=211 and 8<=y<=119:
        return [round(float(x),3),round(float(y),3)],history
