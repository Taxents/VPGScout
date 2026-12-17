"""Cross-fitted chance quality and possession value for FC Clubs 11v11.

The coordinates are oriented toward the target. An observation can never
supply its own target. Only resolved attempts and controls are modelled.
Sparse, uninformative or out-of-domain predictions remain unavailable.
"""
from functools import lru_cache
import math
import numpy as np


def features(x,y):
    # Relative distance and goal aperture. Only the pitch and goal dimensions
    # are supplied. All coefficients are estimated on this game's observations.
    depth=max(105-x,0.05)
    angle=math.atan2(37.66-y,depth)-math.atan2(30.34-y,depth)
    return (1.,-math.log1p(math.hypot(depth,34-y)),math.log1p(12*angle))


def probability(z):
    return 1/(1+np.exp(-np.clip(z,-25.,25.)))


def fit(x,y,weight):
    mean=np.average(x[:,1:],axis=0,weights=weight)
    sd=np.maximum(np.sqrt(np.average((x[:,1:]-mean)**2,axis=0,weights=weight)),.03)
    a=x.copy()
    a[:,1:]=(a[:,1:]-mean)/sd
    goals=weight@y
    intercept=math.log((goals+.5)/(weight.sum()-goals+.5))
    beta=np.array([intercept,0.,0.])
    penalty=np.diag([0.,4.,4.])
    for _ in range(24):
        p=probability(a@beta)
        gradient=a.T@(weight*(y-p))-penalty@beta
        info=a.T@((weight*p*(1-p))[:,None]*a)+penalty
        step=np.linalg.solve(info,gradient)
        beta+=np.clip(step,-1.5,1.5)
        if np.max(np.abs(step))<1e-6:
            break
    beta[1:]/=sd
    beta[0]-=mean@beta[1:]
    return beta


class Estimate:
    """Independent validation and fitting after omitting the target match."""

    def __init__(self,blocks,kind):
        self.kind=kind
        self.blocks={mid:rows for mid,rows in blocks.items() if rows}
        if kind not in ("controls","chances"):
            raise ValueError("unknown value target")
        for rows in self.blocks.values():
            if any(not (0<=x<=105 and 0<=y<=68 and outcome in (0,1)) for x,y,outcome in rows):
                raise ValueError("invalid value observation")

    @lru_cache(maxsize=256)
    def model(self,exclude=None):
        data=[(mid,x,y,goal) for mid,rows in self.blocks.items() if mid!=exclude for x,y,goal in rows]
        games=sorted(set(r[0] for r in data))
        positives=sum(r[-1] for r in data)
        meta=dict(fixtures=len(games),samples=len(data),goals=int(positives),available=False)
        # Sparse selected examples cannot stand in for every shot. Require
        # several independent games with each outcome before testing a fit.
        need=80 if self.kind=="chances" else 300
        if (len(data)<need or len(games)<12 or min(positives,len(data)-positives)<20
                or min(len({r[0] for r in data if r[-1]==label}) for label in (0,1))<7):
            return meta,None,None
        ids=np.asarray([r[0] for r in data])
        x=np.asarray([features(*r[1:3]) for r in data])
        y=np.asarray([r[3] for r in data],float)
        # Cap the influence of a stream with much more readable HUD.
        counts={mid:len(self.blocks[mid]) for mid in games}
        cap=2*float(np.median(list(counts.values())))
        w=np.asarray([min(1.,cap/counts[r[0]]) for r in data])
        probs=np.zeros_like(y)
        baseline=np.zeros_like(y)
        # The unit of the split is the full fixture, including both streams.
        # Limit the number of folds for large, continuously growing archives.
        for group in np.array_split(games,min(len(games),12)):
            test=np.isin(ids,group)
            train=~test
            if len(set(y[train]))<2:
                return meta,None,None
            beta=fit(x[train],y[train],w[train])
            probs[test]=probability(x[test]@beta)
            baseline[test]=np.average(y[train],weights=w[train])
        mse=lambda p:float(np.average((p-y)**2,weights=w))
        meta.update(brier=round(mse(probs),6),baseline=round(mse(baseline),6))
        if (mse(probs)>=mse(baseline)*.98
                or abs(float(np.average(probs-y,weights=w)))>.04):
            return meta,None,None
        beta=fit(x,y,w)
        if not np.isfinite(beta).all():
            return meta,None,None
        # A match-excluded model must value a clear close chance more highly
        # than a distant one and must not reward a worse angle at equal depth.
        if (np.dot(features(95.,34.),beta)<=np.dot(features(80.,34.),beta)
                or np.dot(features(93.,34.),beta)<np.dot(features(93.,53.),beta)):
            return meta,None,None
        meta["available"]=True
        return meta,beta,np.array([r[1:3] for r in data])

    def predict(self,mid,point):
        _,beta,pts=self.model(mid)
        x,y=point
        if beta is None or not 0<=x<=105 or not 0<=y<=68:
            return
        # Reflect the two flanks. Avoid extrapolating from remote shots.
        near=((pts[:,0]-x)**2+(np.abs(pts[:,1]-34)-abs(y-34))**2)
        radius=7.5 if self.kind=="chances" else 13
        if np.count_nonzero(near<radius**2)<5:
            return
        return float(probability(np.dot(features(x,y),beta)))


def models(summaries):
    return {key:Estimate({mid:(s.get("focus") or {}).get("model",{}).get(key,[]) for mid,s in summaries.items()},key)
            for key in ("chances","controls")}
