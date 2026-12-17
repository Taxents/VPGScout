"""Resolve close passes at playback rate by bending only estimated paths."""
from collections import Counter
import numpy as np
from .state_motion import table,METRES
from .continuous_replay import shots


def curves(fs):
    pts=np.array([table(f)[:22] for f in fs])
    path=np.empty(((len(fs)-1)*5+1,22,2))
    path[::5]=pts[:,:,:2]
    for k in range(1,5):
        path[k::5]=pts[:-1,:,:2]*(1-k/5)+pts[1:,:,:2]*(k/5)
    for t,f in enumerate(fs[:-1]):
        for j,row in f.get('motion30',[]):
            if j<22:path[5*t+1:5*t+5,j]=row
    movable=np.isin(pts[:,:,2],[2,5,6,7])
    permitted=np.zeros(path.shape[:2],bool)
    permitted[::5]=movable
    for k in range(1,5):permitted[k::5]=movable[:-1]|movable[1:]
    # Boundaries and their neighbours set the reset association.
    permitted[:6]=False
    permitted[-6:]=False
    return path*METRES,permitted


def distance(path):
    return np.linalg.norm(path,axis=-1)


def candidates(path,allowed):
    for side in (0,11):
        a,b=np.triu_indices(11,1)
        p=path[:,side:side+11]
        d=distance(p[:,a]-p[:,b])
        for t,k in zip(*np.where(d<.5)):
            j,l=side+a[k],side+b[k]
            if allowed[t,j] or allowed[t,l]:yield float(d[t,k]),int(t),int(j),int(l)


def correct(path,permitted):
    original=path.copy()
    for _,tick,j,k in sorted(candidates(path,permitted)):
        if distance(path[tick,j]-path[tick,k])>=.5:continue
        lo=max(0,tick-16)
        hi=min(len(path),tick+17)
        t=tick-lo
        seq=path[lo:hi]
        prior=original[lo:hi]
        dr=seq[:,j]-seq[:,k]
        centre=t+np.argmin(distance(dr[t-2:t+3]))-2
        # The nearest miss determines the passing side. Reject a head-on
        # ambiguity if there is no measurable perpendicular separation.
        v=dr[centre+3]-dr[centre-3]
        if distance(v)<.15:continue
        axis=np.array([-v[1],v[0]])/distance(v)
        cross=axis@dr[centre]
        if abs(cross)<.045:continue
        axis*=np.sign(cross)
        missing=.63-abs(cross)
        weights=[]
        for slot in (j,k):
            fixed=np.flatnonzero(~permitted[lo:hi,slot])
            left=max([u for u in fixed if u<=centre],default=0)
            right=min([u for u in fixed if u>=centre],default=len(seq)-1)
            w=np.zeros(len(seq))
            if min(centre-left,right-centre)>=4:
                idx=np.arange(len(seq))-centre
                radius=np.where(idx<0,min(centre-left,13),min(right-centre,13))
                w=.5+.5*np.cos(np.minimum(1,np.abs(idx)/radius)*np.pi)
            weights.append(w)
        count=sum(bool(np.any(w)) for w in weights)
        if not count:continue
        result=seq.copy()
        for slot,w,sign in zip((j,k),weights,(1,-1)):
            result[:,slot]+=sign*missing/count*w[:,None]*axis
        if distance(result[:,j]-result[:,k]).min()<.515:continue
        if distance(result[:,[j,k]]-prior[:,[j,k]]).max()>.58:continue
        if distance(np.diff(result[:,[j,k]],axis=0)).max()>.596:continue
        old=distance(np.diff(seq[:,[j,k]],n=2,axis=0))
        new=distance(np.diff(result[:,[j,k]],n=2,axis=0))
        if (new>np.maximum(.065,old+.025)).any():continue
        others=[m for m in range(11*(j//11),11*(j//11+1)) if m not in (j,k)]
        def space(p):return distance(p[:,[j,k],None]-p[:,None,others])
        if (space(result)<np.minimum(.78,space(seq))-1e-6).any():continue
        seq[:]=result
    return original


def recover(fs):
    stats=Counter()
    for a,b in shots(fs):
        if b-a<5:continue
        path,allowed=curves(fs[a:b])
        original=correct(path,allowed)
        changed=distance(path-original)>1e-6
        if not changed.any():continue
        assert not (changed&~allowed).any()
        for i in range(b-a-1):
            t=5*i
            slots=np.flatnonzero(changed[t:t+6].any(0)).tolist()
            if not slots:continue
            f=fs[a+i]
            backup={k:f[k] for k in ('team','other','motion30') if k in f}
            row=dict(f,spacing_prior=backup,team=f['team'].copy(),other=f['other'].copy(),
                     motion30=[v for v in f.get('motion30',[]) if v[0] not in slots])
            for j in slots:
                pts=(path[t:t+5,j]/METRES).round(4).tolist()
                if changed[t,j]:
                    side=('team','other')[j//11]
                    p=row[side][j%11]
                    row[side][j%11]=[p[0],*pts[0],*p[3:]]
                    stats['estimated_points']+=1
                row['motion30'].append([j,pts[1:]])
                stats['curves']+=1
            fs[a+i]=row
    return stats


def restore_and_check(frames):
    if not any('spacing_prior' in f for f in frames):return frames
    base=[]
    for f in frames:
        if 'spacing_prior' in f:
            f=f.copy()
            del f['motion30']
            f.update(f.pop('spacing_prior'))
        base.append(f)
    replay=base.copy()
    recover(replay)
    assert replay==frames
    return base
