"""Anonymous HUD evidence recovery. No lineup or tactical inference."""
import numpy as np
from scipy.optimize import linear_sum_assignment
from .anonymous_geometry import geometry


def links(a,b,radius=4.5):
    """Mutually unambiguous one-to-one motion neighbours."""
    if not len(a) or not len(b):return []
    dist=np.linalg.norm(a[:,None,:2].astype(float)-b[None,:,:2],axis=2)
    u,v=linear_sum_assignment(np.where(dist<=radius,dist,1000))
    return [(int(i),int(j)) for i,j in zip(u,v) if dist[i,j]<=radius
            and (dist[i]<dist[i,j]+.85).sum()==1 and (dist[:,j]<dist[i,j]+.85).sum()==1]


def recover_layout(rows,states,live,cuts,fps=6):
    """Unknown input used the normal crop. Require four persistent disc trails."""
    if not len(rows)==len(states)==len(live):raise ValueError('Mismatched samples')
    fixed=list(map(int,states))
    cuts=set(cuts)
    left=None
    for i,mode in enumerate(states):
        if i in cuts or not live[i]:left=None
        if not live[i] or not mode:continue
        if mode==1 and left is not None and 1<i-left<=fps+1:
            active=None
            for j in range(left,i+1):
                p=rows[j][rows[j][:,3]>=215]
                if not 4<=len(p)<=11:break
                if active is None:active=set(range(len(p)))
                else:active={b for a,b in links(prev,p) if a in active}
                if len(active)<4:break
                prev=p
            else:
                fixed[left+1:i]=[1]*(i-left-1)
        left=i if mode==1 else None
    return fixed


def weak_paths(rows,live,cuts,channel=2):
    """Use weak detections only inside paths with strong evidence at both ends."""
    cuts=set(cuts)
    updated=[r.copy() for r in rows]
    prev=np.empty((0,2))
    trails={}
    for i,r in enumerate(rows):
        if i in cuts or not live[i]:
            trails={}
            prev=np.empty((0,2))
        if not live[i]:continue
        idx=np.flatnonzero(r[:,channel]>=104)
        p=r[idx]
        incoming={b:trails[a] for a,b in links(prev,p) if a in trails}
        trails={}
        for k,j in enumerate(idx):
            trail=incoming.get(k)
            if r[j,channel]>=215:
                if trail:
                    for t,u in trail:updated[t][u,channel]=215
                trails[k]=[]
            elif trail is not None and len(trail)<4:
                trails[k]=trail+[(i,j)]
        prev=p
    # Reject all additions to overfull frames. Preserve original evidence.
    for i,r in enumerate(updated):
        if (r[:,channel]>=215).sum()>11:updated[i]=rows[i].copy()
    return updated


def reconstruct(rows,states,live,cuts):
    fixed=recover_layout(rows,states,live,cuts)
    boundaries=set(cuts)|{i for i in range(1,len(fixed)) if fixed[i]!=fixed[i-1]}
    accepted=[bool(s and l) for s,l in zip(fixed,live,strict=True)]
    supported=weak_paths(rows,accepted,boundaries)
    tri,disc=geometry(supported,accepted,boundaries)
    return fixed,boundaries,tri,disc

