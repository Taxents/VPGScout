"""Cross-broadcast HUD registration using marker motion, independent of the ball class."""
import cv2
import numpy as np
from scipy.spatial.distance import cdist


def points(rows):
    return [np.asarray([p[1:] for p in row[0][:14]],float).reshape(-1,2) for row in rows]


def vote(a,b,lag,radius=7):
    n=len(a)
    shifts=np.vstack([(a[i][:,None,:]-b[i+lag][None,:,:]).reshape(-1,2)
                      for i in range(9,n-9)])
    h=np.histogram2d(*shifts.T,bins=radius*2+1,range=[[-radius-.5,radius+.5]]*2)[0]
    smoothed=cv2.GaussianBlur(h,(5,5),1)
    peak=np.unravel_index(smoothed.argmax(),smoothed.shape)
    return float(smoothed[peak]),(np.asarray(peak)-radius).tolist()


def associate(a,b,shift):
    if not len(a) or not len(b):return []
    cost=cdist(a,b+shift)
    hits=[]
    for i,j in enumerate(cost.argmin(axis=1)):
        d=cost[i,j]
        if d>2 or (cost[i]<d+1).sum()!=1 or (cost[:,j]<d+1).sum()!=1:continue
        hits.append([*a[i].tolist(),*(b[j]+shift).tolist()])
    return hits


def registration(left,right,fixed=None):
    if len(left)!=len(right) or len(left)<60:raise ValueError('Short or unequal views')
    a,b=points(left),points(right)
    scores={lag:vote(a,b,lag) for lag in range(-9,10)}
    lag=max(scores,key=scores.get)
    peak,shift=scores[lag]
    control=max(scores[j][0] for j in (-9,9))
    if (lag!=0 or peak<10 or peak<control*2.5 or
        any(abs(v)>=7 for v in shift) or
        (fixed is not None and np.linalg.norm(np.subtract(fixed,shift))>1.5)):
        raise ValueError('Motion does not confirm the clock')
    offset=fixed if fixed is not None else shift
    matches=[associate(p,q,offset) for p,q in zip(a,b,strict=True)]
    wrong=[associate(a[i],b[i+9],offset) for i in range(9,len(a)-9)]
    count=sum(map(len,matches[9:-9]))
    wrong_count=sum(map(len,wrong))
    if count<2*wrong_count or count<len(matches)//2:raise ValueError('Weak spatial support')
    return dict(shift=offset,measured=shift,lag_frames=lag,score=round(peak,3),
                control=round(control,3),paired=count,mistimed=wrong_count,matches=matches)


def ball_runs(left,right,shift):
    """High-contrast gold lead, ambiguous secondary gold candidates, sustained motion."""
    from .replay_motion import distance
    matches={}
    for i,(l,r) in enumerate(zip(left,right,strict=True)):
        if not l[2] or l[2][0][0]<65:continue
        p=l[2][0][1:]
        other=[[x+shift[0],y+shift[1]] for q,x,y in r[2][:5]]
        near=[q for q in other if np.linalg.norm(np.subtract(q,p))<=2.6]
        if len(near)==1:matches[i]=[*p,*near[0]]
    out=[]
    segment=[]
    for i,v in matches.items():
        if segment and (i!=segment[-1][0]+1 or distance(segment[-1][1:],v)>7.1):
            if len(segment)>=3:out.append(segment)
            segment=[]
        segment.append([i,*v])
    if len(segment)>=3:out.append(segment)
    return out

