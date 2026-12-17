"""Recover unused radar tracks with two-sided assignment and collision checks."""
from collections import Counter
import numpy as np
from .continuous_replay import shots
from .state_open_runs import best,options,nearby
from .state_motion import table,METRES
from .path_completion import gaps


def readings(row):
    # Reject crowded false textures, uncertain sides and bright ball peaks.
    r=np.asarray(row,float)
    side=r[:,2:4].argmax(axis=1)
    strength=r[:,2:4].max(axis=1)
    select=(strength>=220)&(r[:,2:4].min(axis=1)<50)&(r[:,4]<55)
    select&=(r[:,0]>=12)&(r[:,0]<=211)&(r[:,1]>=8)&(r[:,1]<=119)
    if r.shape[1]<13:raise ValueError('Missing marker colours')
    select&=np.where(side==0,np.ptp(r[:,10:13],axis=1)>=12,
                     (r[:,12]-r[:,11]>=18)&(r[:,12]-r[:,10]>=13))
    counts=np.bincount(side[select],minlength=2)
    if min(counts)<4 or max(counts)>14 or sum(counts)<12:return np.empty((0,6))
    return np.c_[r[select,:2]*METRES,side[select],np.zeros((sum(select),2)),strength[select]]


def solve(fs,rows):
    for a,b in shots(fs):
        if b-a<7:continue
        pos=np.array([table(f)[:22] for f in fs[a:b]])
        xy=pos[:,:,:2]*METRES
        weak=pos[:,:,2]==7
        if not weak.any():continue
        views=options(xy,weak,[readings(r) if w.any() else np.empty((0,6))
                               for r,w in zip(rows[a:b],weak)])
        runs=[]
        for j in range(22):
            for l,r in gaps(0,b-a,lambda i:weak[i,j]):
                if r-l<7:continue
                left=xy[l-1,j] if l else None
                right=xy[r,j] if r<b-a else None
                if left is None and right is None:continue
                runs.append((j,l,r,left,right))
        while runs:
            choices=[]
            for idx,(j,l,r,left,right) in enumerate(runs):
                if sum(len(v)>0 for v in views[l:r])<7:continue
                def fit(u,v):
                    before=xy[u-1,j] if u else None
                    after=xy[v,j] if v<len(xy) else None
                    return best(xy,j,u,v,views,before,after,radar_only=True)
                full=fit(l,r)
                parts=[(l,r,full)] if full else []
                if not full:
                    for u,v in best(xy,j,l,r,views,left,right,partial=True) or []:
                        if v-u<7 or u>l and v<r:continue
                        candidate=fit(u,v)
                        if candidate:parts.append((u,v,candidate))
                for u,v,(value,path,hits) in parts:
                    if np.linalg.norm(np.ptp(path,axis=0))<2.5:continue
                    # At least one real end must identify the slot. A weak
                    # guide can constrain the join, never establish the link.
                    if not (u==l and left is not None or v==r and right is not None):continue
                    start,end=max(u-1,0),min(v+1,len(xy))
                    trial=xy.copy()
                    trial[u:v,j]=path
                    if np.any(nearby(trial,j,start,end)<np.minimum(.75,nearby(xy,j,start,end))-1e-6):continue
                    choices.append((value,idx,u,v,path,hits))
            if not choices:break
            score,k,l,r,path,hits=max(choices,key=lambda p:p[0])
            j,*_=runs.pop(k)
            # When another slot has the same claim, leave both unresolved.
            if any(idx!=k and abs(val-score)<1 and max(l,u)<min(r,v) and
                   np.min(np.linalg.norm(path[max(l,u)-l:min(r,v)-l]-q[max(l,u)-u:min(r,v)-u],axis=1))<1.6
                   for val,idx,u,v,q,_ in choices):
                continue
            xy[l:r,j]=path
            for i,p in enumerate(path,l):
                views[i]=views[i][np.linalg.norm(views[i][:,:2]-p,axis=1)>1.65]
            yield j,a+l,(path/METRES).round(3).tolist(),[a+l+h for h in hits]


def recover(fs,rows):
    stats=Counter()
    for j,start,path,hits in solve(fs,rows):
        side=('team','other')[j//11]
        for i,p in enumerate(path,start):
            f=fs[i]
            prior=f[side][j%11]
            if prior[3]!=7:raise ValueError('Occupied slot')
            players=f[side].copy()
            players[j%11]=[prior[0],*p,6,prior[4]]
            f[side]=players
            f['supports']={**f['supports'],side:{**f['supports'][side],str(prior[0]):hits}}
            f.setdefault('radar_players',{})[str(j)]=[start,len(path)]
        stats['player_runs']+=1
        stats['player_samples']+=len(path)
        stats['player_hits']+=len(hits)
    return stats
