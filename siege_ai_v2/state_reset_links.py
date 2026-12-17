"""Bridge individual anonymous tracks across solver resets, retaining the cut.

The incoming map is indexed by the outgoing side's slots. A missing edge
is explicit. No slot number or player identity is transferred by default.
"""
from collections import Counter
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .state_geometry import METRES


def adjacent(frames):
    for i in range(1,len(frames)):
        if frames[i]['cut'] and frames[i]['live'] and frames[i-1]['live']:
            yield i


def read(f,side):
    row=np.array([p[1:4] for p in f[side]],float)
    return row[:,:2]*METRES,row[:,2]!=7


def assignment(frames,i,side):
    a,b=frames[i-1:i+1]
    p,ok=read(a,side)
    q,valid=read(b,side)
    distance=cdist(p,q)
    cost=distance.copy()
    if i>=2 and not a['cut'] and frames[i-2]['live']:
        x,seen=read(frames[i-2],side)
        prediction=cdist(2*p-x,q)
        cost+=np.where(seen[:,None],.32*(prediction-distance),0)
    if i+1<len(frames) and not frames[i+1]['cut'] and frames[i+1]['live']:
        x,seen=read(frames[i+1],side)
        prediction=cdist(p,2*q-x)
        cost+=np.where(seen[None,:],.32*(prediction-distance),0)
    cost[(distance>2.95)|~ok[:,None]|~valid[None,:]]=1000
    # A dummy destination lets the optimizer decline every ambiguous edge.
    matrix=np.c_[cost,np.full((11,11),2.85)]
    row,col=linear_sum_assignment(matrix)
    total=matrix[row,col].sum()
    mapping=[-1]*11
    for j,k in zip(row,col):
        if k>=11:continue
        rival=matrix.copy()
        rival[j,k]=1000
        alt=rival[linear_sum_assignment(rival)].sum()
        if alt-total<.4:continue
        mapping[j]=int(k)
    # Check the swept segment even between 30 Hz output samples.
    for j,k in enumerate(mapping):
        if k<0:continue
        for u in range(j):
            v=mapping[u]
            if v<0:continue
            d=p[j]-p[u]
            change=q[k]-q[v]-d
            t=np.clip(-d@change/max(change@change,1e-8),0,1)
            if np.linalg.norm(d+t*change)<min(.65,np.linalg.norm(d),np.linalg.norm(d+change))-1e-5:
                mapping[u]=mapping[j]=-1
                break
    # Unmatched guides hold until the reset. Never move a linked player
    # through one of those guides, including after another edge was removed.
    while True:
        held=p[np.array(mapping)<0]
        removed=False
        for j,k in enumerate(mapping):
            if k<0:continue
            d=p[j]-held
            change=q[k]-p[j]
            t=np.clip(-d@change/max(change@change,1e-8),0,.8)
            if np.any(np.linalg.norm(d+t[:,None]*change,axis=1)<np.minimum(.55,np.linalg.norm(d,axis=1))-1e-5):
                mapping[j]=-1
                removed=True
        if not removed:return mapping


def solve(frames,i,flow):
    a,b=frames[i-1:i+1]
    if not (a['live'] and b['live'] and b['cut']):return
    if any(f.get('stop') or f.get('goal_region') for f in (a,b)):return
    v=np.asarray(flow)
    if v.shape!=(5,4) or not np.isfinite(v).all():return
    if v[:,2].min()<45 or v[:,3].max()>10 or np.linalg.norm(v[:,:2],axis=1).max()>25:return
    if a.get('camera_pose') and b.get('camera_pose'):
        left,right=np.array(a['camera_pose']),np.array(b['camera_pose'])
        if np.linalg.norm(left[:2]-right[:2])>4 or abs(left[2]-right[2])>.006:return
    links={side:assignment(frames,i,side) for side in ('team','other')}
    counts=[sum(k>=0 for k in mapping) for mapping in links.values()]
    if min(counts)<5 or sum(counts)<14:return
    step=np.linalg.norm((np.array(a['ball'][:2])-b['ball'][:2])*METRES)
    if not np.isfinite(step) or step>7.4:return
    links['ball']=bool(a['ball'][2]!=7 and b['ball'][2]!=7 and
                       not (a.get('flight3d') or b.get('flight3d')))
    return links


def recover(frames,rows,stats):
    for i in adjacent(frames):
        flow=[r[0] for r in rows[5*i-2:5*i+3]]
        links=solve(frames,i,flow)
        if links:
            frames[i]['reset_link']=links
            frames[i]['reset_flow']=flow
            stats['linked_resets']+=1
            stats['linked_players']+=sum(k>=0 for s in ('team','other') for k in links[s])
            stats['linked_balls']+=int(links['ball'])


def audit(frames):
    stats=Counter()
    for i,f in enumerate(frames):
        if 'reset_link' in f or 'reset_flow' in f:
            assert i and f.get('reset_link') and f['reset_link']==solve(frames,i,f['reset_flow'])
    for i in adjacent(frames):
        stats['boundaries']+=1
        a,b=frames[i-1:i+1]
        links=b.get('reset_link',{})
        stats['linked']+=bool(links)
        count=0
        for side in ('team','other'):
            p,_=read(a,side)
            q,_=read(b,side)
            for j,k in enumerate(links.get(side,[-1]*11)):
                if k<0:continue
                count+=1
                stats['reordered']+=int(j!=k)
                assert np.linalg.norm(p[j]-q[k])<=3
        stats['players']+=count
        ball=bool(links.get('ball') or a.get('flight3d',{}).get('samples'))
        stats['ball']+=ball
        stats['complete']+=count==22 and ball
    return stats
