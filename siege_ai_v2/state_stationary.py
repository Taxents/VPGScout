"""Reject spurious excursions when one feed pans away from a stationary ball."""
import numpy as np
from .replay_motion import distance


def windows(frames):
    last=None
    for i,f in enumerate(frames):
        if not f['live'] or f.get('stop') or f.get('goal_region') or f.get('flight3d') or f['control']!='unknown':
            last=None
            continue
        if f['ball'][2]!=1:continue
        if last is not None and 3<=i-last<=30 and last and i+1<len(frames):
            ends=[frames[k] for k in (last-1,last,i,i+1)]
            if (all(r['live'] and r['ball'][2]==1 and distance(r['ball'],f['ball'])<1 for r in ends)
                and any(r['cut'] for r in frames[last+1:i+1])
                and max(distance(r['ball'],f['ball']) for r in frames[last+1:i])>4
                and not any(22==j for j,_ in frames[last].get('motion30',[]))):
                yield last,i
        last=i


def collect(peer,a,b):
    # Include the half-second around the excursion to cover timing uncertainty.
    return [[r[0],r[1][0] if r[1] else []] for r in peer[5*(a-1):5*(b+2)]]


def stationary(data,n):
    if len(data)!=5*(n+3) or any(len(v)!=4 or len(p)!=3 for v,p in data):return False
    flow,ball=(np.asarray(x,float) for x in zip(*data))
    if not np.isfinite(flow).all() or not np.isfinite(ball).all():return False
    if flow[:,2].min()<75 or flow[:,3].max()>4 or abs(flow[:,:2]).max()>.4:return False
    if abs(flow[:,:2].cumsum(axis=0)).max()>1.5:return False
    if ball[:,2].min()<.9 or ball[:,2].max()>1:return False
    if (ball[:,:2]<[25,60]).any() or (ball[:,:2]>[935,450]).any():return False
    return bool(np.linalg.norm(ball[:,:2]-np.median(ball[:,:2],axis=0),axis=1).max()<=2)


def apply(frames,a,b,data):
    # The peer proves stillness, not world coordinates. Interpolate only
    # between the two independent radar fixes and retain estimate status.
    for i in range(a+1,b):
        f=frames[i]
        prior={k:f[k] for k in ('ball','supports','motion30') if k in f}
        xy=[round(((b-i)*x+(i-a)*y)/(b-a),3) for x,y in zip(frames[a]['ball'][:2],frames[b]['ball'][:2])]
        row=dict(f,stationary_prior=prior,ball=[*xy,6],supports=dict(f['supports'],ball=[a,b]))
        if 'motion30' in f:row['motion30']=[m for m in f['motion30'] if m[0]!=22]
        frames[i]=row
    frames[a+1]['stationary_proof']=[b,data]


def recover(frames,peer,stats):
    if peer is None:return
    for a,b in list(windows(frames)):
        data=collect(peer,a,b)
        if stationary(data,b-a):
            apply(frames,a,b,data)
            stats['stationary_ball_estimates']+=b-a-1


def original(f):
    if 'stationary_prior' not in f:return f
    row=f.copy()
    row.update(row.pop('stationary_prior'))
    row.pop('stationary_proof',None)
    return row


def restore_and_check(frames):
    base=[original(f) for f in frames]
    assert not any('stationary_proof' in f for f in base)
    valid=set(windows(base))
    replay=base.copy()
    for i,f in enumerate(frames):
        if 'stationary_proof' in f:
            b,data=f['stationary_proof']
            assert (i-1,b) in valid and stationary(data,b-i+1)
            apply(replay,i-1,b,data)
    assert replay==frames
    return base
