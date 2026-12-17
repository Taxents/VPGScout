"""Cross-fitted interaction model for anonymous players. Coordinates in metres.

Train on observed tracklets only. A fold excludes the test time block as well
as all training paths touching it. The model never learns from its own outputs.
"""
from collections import defaultdict
import numpy as np
from .state_geometry import METRES,ORIGIN

SIDES=('team','other')
DIRECT=(1,3,4)


def slow_deep(history):
    """Direct history in metres, most recent anchor first."""
    speed=np.max(np.linalg.norm(np.diff(history,axis=-2),axis=-1),axis=-1)
    return ((abs(history[...,0,0]-52.5)>38)&(abs(history[...,0,1]-34)<12)&(speed<.7))


def tensor(frames):
    x=np.full((len(frames),23,2),np.nan)
    for i,f in enumerate(frames):
        if not f['live']:continue
        for s,key in enumerate(SIDES):
            for j,p in enumerate(f[key]):
                if p[3] in DIRECT:x[i,11*s+j]=p[1:3]
        if f['ball'] and f['ball'][2] in DIRECT:x[i,22]=f['ball'][:2]
    return (x-ORIGIN)*METRES


def graph(x,starts,ends,idx):
    # Messages from nearby teammates and opponents, with the target excluded.
    a,b=x[starts,:22],x[ends,:22]
    centre=x[starts,idx]
    dr=a-centre[:,None]
    norm=np.linalg.norm(dr,axis=2)
    same=np.arange(22)[None,:]//11==idx[:,None]//11
    valid=np.isfinite(norm)&np.isfinite(b[:,:,0])&(norm>.35)
    self_mask=np.arange(22)[None,:]==idx[:,None]
    valid&=~self_mask
    w=np.where(valid,1/(1+(norm/12)**2),0)
    flow=np.nan_to_num(b-a)
    msgs=[]
    for group in (same,~same):
        weight=w*group
        mass=np.sum(weight,axis=1,keepdims=True)
        msgs.append(np.sum(flow*weight[:,:,None],axis=1)/np.maximum(.5,mass))
    return msgs


def features(x,a,b,p,step):
    short=x[a,p]-x[a-step,p]
    long=(x[a,p]-x[a-3*step,p])/3
    previous=x[a-step,p]-x[a-2*step,p]
    near,opponent=graph(x,a,b,p)
    duration=abs(b-a)[:,None]
    speed=np.linalg.norm(long,axis=1,keepdims=True)
    ball=np.nan_to_num(x[a,22]-x[a,p])
    ball/=np.maximum(8,np.linalg.norm(ball,axis=1,keepdims=True))
    return np.concatenate([short*duration,previous*duration,long*duration,
                           long*duration*speed,near,opponent,ball,ball*speed],axis=1)


class Imputer:
    def __init__(self,frames):
        self.x=tensor(frames)
        self.boundaries=np.cumsum([int(f['cut'] or not f['live'] or f.get('stop',False))
                                   for f in frames])
        self.models={}
        self.report={}
        self.cache={}

    def train(self,h):
        if h in self.report:return
        x=self.x
        ok=np.isfinite(x[:,:22,0])
        sets=[]
        for sign in (-1,1):
            t=np.arange(3+h,len(x)-3-h)
            if not len(t):continue
            u=t+sign*h
            good=ok[t]&ok[u]&ok[t-sign]&ok[t-2*sign]&ok[t-3*sign]
            good&=(self.boundaries[u]==self.boundaries[t-3*sign])[:,None]
            # Require intermediate observations to exclude slot breaks.
            for j in range(1,h+1):
                good&=ok[t+j*sign]
                good&=np.linalg.norm(x[t+j*sign,:22]-x[t+(j-1)*sign,:22],axis=2)<2.05
            i,p=np.where(good)
            if not len(i):continue
            # Deterministic stride, avoiding many near-identical adjacent examples.
            j=np.arange(0,len(i),max(1,len(i)//6000))
            a,b,p=t[i[j]],u[i[j]],p[j]
            sets.append((features(x,a,b,p,sign),x[b,p]-x[a,p],a,b,a-3*sign))
        self.report[h]=dict(n=0)
        if not sets:return
        design,y,a,b,start=[np.concatenate(group) for group in zip(*sets)]
        errors=[];hold=[];linear=[]
        # Calibrate on a different fold from both training and prediction.
        folds=(b//180)%5
        for fold in range(5):
            cal=(fold+1)%5
            clean=(a//180==b//180)&(start//180==b//180)
            train=clean&(folds!=fold)&(folds!=cal)
            valid=clean&(folds==cal)
            test=clean&(folds==fold)
            if train.sum()<180 or valid.sum()<60:continue
            A=design[train]
            coef=np.linalg.solve(A.T@A+np.eye(A.shape[1])*10,A.T@y[train])
            residual=np.linalg.norm(design[valid]@coef-y[valid],axis=1)
            q=float(np.quantile(residual,.9))
            self.models[h,fold]=(coef,q)
            errors.extend(np.linalg.norm(design[test]@coef-y[test],axis=1))
            linear.extend(np.linalg.norm(design[test,4:6]-y[test],axis=1))
            hold.extend(np.linalg.norm(y[test],axis=1))
        if errors:
            self.report[h]=dict(n=len(errors),median=float(np.median(errors)),
                                p90=float(np.quantile(errors,.9)),within_1_6=float(np.mean(np.array(errors)<=1.6)),
                                hold=float(np.median(hold)),velocity=float(np.median(linear)))

    def predict(self,t,j,a):
        key=(t,j,a)
        if key in self.cache:return self.cache[key]
        step=1 if t>a else -1
        h=abs(t-a)
        if not 1<=h<=24 or not 0<=a-3*step<len(self.x):return
        if self.boundaries[t]!=self.boundaries[a-3*step]:return
        prev=self.x[a-step*np.arange(4),j]
        if not np.isfinite(prev).all() or np.max(np.linalg.norm(np.diff(prev,axis=0),axis=1))>1.95:return
        self.train(h)
        model=self.models.get((h,(t//180)%5))
        if model is None:return
        coef,q=model
        feat=features(self.x,np.array([a]),np.array([t]),np.array([j]),step)
        pred=prev[0]+(feat@coef)[0]
        self.cache[key]=(pred,q,[a-k*step for k in range(4)])
        return self.cache[key]
