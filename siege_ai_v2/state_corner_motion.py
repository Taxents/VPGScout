"""Display guides for a corner where the broadcast returns on a new setup."""
import numpy as np
from .state_geometry import METRES
from .replay_motion import distance


def shape(path,hits,peaks,kick=None):
    # The repeated corner location is evidence of a set piece. The taker
    # standing beside the ball is an estimate, never a new radar detection.
    first=peaks[0]
    corner=np.array(first[:2])*METRES
    held=[i+1 for i,p in enumerate(peaks) if p and distance(p,first)<1.5]
    release=max(t for t in held if t-1 in held)
    if kick is not None:release=max(release,kick)
    right=path[-1]
    near=np.linalg.norm(right-corner,axis=1)
    # Choose the team with a deep player at the opposite goal. If this
    # cannot be established, leave the anonymous guides unchanged.
    far=np.array([208 if first[0]<111 else 14,64])*METRES
    ids=np.flatnonzero(np.linalg.norm(right-far,axis=1)<12)
    if len(ids) and len(set(ids//11))==1:
        side=int(ids[0]//11)
        options=[j for j in range(side*11,side*11+11) if not (hits[:,j]>=0).any()]
        if options and np.min(np.linalg.norm(path[1]-corner,axis=1))>2.5:
            j=min(options,key=lambda k:near[k])
            if near[j]<(len(path)-1-release)*1.8:
                path[:release+1,j]=corner
                path[release:,j]=np.linspace(corner,right[j],len(path)-release)
    # Separate crossing guides at their closest subframe. Both endpoints
    # and all agreements between forward and reverse tracking are fixed.
    free=np.vstack([np.zeros((1,22),bool),hits<0,np.zeros((1,22),bool)])
    for _ in range(12):
        changed=False
        for start in (0,11):
            a,b=np.triu_indices(11,1)
            a+=start
            b+=start
            rel=path[:,a]-path[:,b]
            delta=np.diff(rel,axis=0)
            u=np.clip(-(rel[:-1]*delta).sum(2)/np.maximum((delta**2).sum(2),1e-8),0,1)
            diff=rel[:-1]+u[:,:,None]*delta
            norm=np.linalg.norm(diff,axis=2)
            for t,k in zip(*np.where(norm<.65)):
                if not t:continue
                v=diff[t,k]/norm[t,k] if norm[t,k]>.001 else np.array([1.,0.])
                for i,w in [(t,1-u[t,k]),(t+1,u[t,k])]:
                    count=int(free[i,a[k]])+int(free[i,b[k]])
                    if not count:continue
                    for j,sign in ((a[k],1),(b[k],-1)):
                        if not free[i,j]:continue
                        step=v*sign*w*min(.24,.68-norm[t,k])/count
                        for z,scale in ((i,1),(i-1,.45),(i+1,.45)):
                            if not free[z,j]:continue
                            new=path[z,j]+step*scale
                            if np.linalg.norm(path[[z-1,z+1],j]-new,axis=1).max()>2.9:continue
                            path[z,j]=new
                            changed=True
        if not changed:break
