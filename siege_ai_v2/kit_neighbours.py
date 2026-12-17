"""Learn the broadcast's range of shirt appearances from spatial radar matches."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist
from .state_dual import bodies,pose,solve_camera
from .state_observations import pairs,compatible_shirts


def labels(rows,x,model,stride=4):
    samples=[]
    for t in range(0,len(rows)//5,stride):
        p=x[t,:22]
        ids=np.flatnonzero(np.isfinite(p[:,0]))
        if len(ids)<9:continue
        body=bodies(rows,t)
        fit=solve_camera(body,p,model)
        if not fit:continue
        cam=pose(model,(fit['scale'],fit['origin'],fit['n'],fit['mean']))
        if cam is None:continue
        cost=cdist(cam.ground(body[:,:2]),p[ids])
        for i,j in pairs(cost,1.05):
            if body[i,3]<.68:continue
            if min(np.partition(cost[i],1)[1],np.partition(cost[:,j],1)[1])<2.1:continue
            samples.append([t,ids[j]//11,*body[i,4:]])
    return np.asarray(samples,float).reshape(-1,5)


def features(x):
    # Keep absolute brightness, but give more weight to relative channels.
    x=np.asarray(x,float)
    return np.c_[x-x.mean(1,keepdims=True),.45*x.mean(1)]


class Shirts:
    def __init__(self,samples):
        self.trees=[cKDTree(features(samples[samples[:,1]==s,2:])) for s in (0,1)]
        self.counts=np.array([tree.n for tree in self.trees])
        if min(self.counts)<40:raise ValueError('Insufficient registered shirt samples')

    def predict(self,x,kits):
        z=features(x)
        distances=np.column_stack([tree.query(z,k=12)[0][:,5:].mean(1) for tree in self.trees])
        distances*=np.cbrt(self.counts/self.counts.mean())
        best=distances.min(1)
        ratio=(distances.max(1)+1)/(best+1)
        valid=(ratio>=1.8)&(best<=18)&compatible_shirts(x,kits)
        return np.where(valid,distances.argmin(1),-1)


def compare(samples):
    result=np.zeros((3,3),int)
    for i,chunk in enumerate(np.array_split(np.unique(samples[:,0]),5)):
        train=samples[(samples[:,0]<chunk.min()-18)|(samples[:,0]>chunk.max()+18)]
        test=samples[np.isin(samples[:,0],chunk)]
        if min(np.bincount(train[:,1].astype(int),minlength=2))<40:return
        kits=np.array([np.median(train[train[:,1]==s,2:],axis=0) for s in (0,1)])
        d=cdist(test[:,2:],kits)
        old=np.where((np.ptp(d,axis=1)>=35)&(d.min(1)<90),d.argmin(1),-1)
        new=Shirts(train).predict(test[:,2:],kits)
        for row,p in zip(result,(old,new,np.where(new>=0,new,old))):
            row+=np.array([(p==test[:,1]).sum(),((p>=0)&(p!=test[:,1])).sum(),(p<0).sum()])
    return result
