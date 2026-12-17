"""Fit all eleven paths of a team together, with one use per detection.

The directed acyclic graph includes the current replay as a fallback.
Each node consumes unit capacity, including those from unused radar peaks.
The LP has an integral optimum by network flow integrality.
"""
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
from scipy.spatial.distance import cdist
from .state_geometry import METRES
from .state_observations import pairs


def observations(frames,side,scans):
    result=[]
    for f,views in zip(frames,scans,strict=True):
        base=np.array([p[1:4] for p in f[side]],float)
        xy=base[:,:2]*METRES
        q=base[:,2].astype(int)
        # One credit per radar dot. A nearby pitch observation stays fixed.
        support=np.zeros((len(xy),2))
        for v,scan in enumerate(views):
            pts=np.array(scan).reshape(-1,4)[:,:2]*METRES
            if len(pts)==0:continue
            dist=cdist(xy,pts)
            for i,j in pairs(dist,1.65):
                support[i,v]=1
            new=pts[dist.min(0)>1.65]
            if len(new):
                xy=np.vstack([xy,new])
                q=np.r_[q,np.zeros(len(new),int)]
                support=np.vstack([support,np.zeros((len(new),2))])
                support[-len(new):,v]=1
        score=np.array([.0,1.55,1.2,1.75,2.4,.65,.85,.05])[q]
        score+=support@np.array([1.5,1.25])
        score[:11]+=np.array([0,2,1.3,1.5,2.4,.4,.7,0])[q[:11]]
        # Do not reward two copies of a single player's position.
        overlap=cdist(xy,xy)
        np.fill_diagonal(overlap,100.)
        for i,j in zip(*np.where(np.triu(overlap<1.6,k=1))):
            k=i if score[i]<score[j] else j
            score[k]-=1.6*(1-overlap[i,j]/1.6)
        result.append((xy,score,q,support))
    return result


def route(obs,lock_edges=False):
    sizes=[len(x[0]) for x in obs]
    offsets=np.cumsum([0,*sizes])
    count=offsets[-1]
    src=2*count
    dst=src+1
    arcs=[]
    def edge(u,v,c):
        arcs.append((int(u),int(v),float(c)))
    for i,(xy,score,q,support) in enumerate(obs):
        for j,s in enumerate(score):
            u=offsets[i]+j
            edge(2*u,2*u+1,-s)
            if i==0 and (not lock_edges or j<11):edge(src,2*u,0)
            if i==len(obs)-1 and (not lock_edges or j<11):edge(2*u+1,dst,0)
        for dt in range(1,min(25,len(obs)-i)):
            right=obs[i+dt][0]
            d=cdist(xy,right)
            valid=d<=(2.98 if dt==1 else 2.12*dt)
            if dt>4:
                # Longer gaps need observed endpoints on both sides.
                valid&=np.isin(q,[1,3,4])[:,None]&np.isin(obs[i+dt][2],[1,3,4])[None,:]
                valid&=d<=1.75*dt
            for j,k in zip(*np.where(valid)):
                speed=d[j,k]/dt
                cost=dt*(.20*speed**2+1.6*max(speed-1.6,0)**2)
                if dt>1:cost+=2.8*(dt-1)
                if j!=k and max(j,k)<11:cost+=.55
                edge(2*(offsets[i]+j)+1,2*(offsets[i+dt]+k),cost)
    u,v,cost=map(np.asarray,zip(*arcs))
    m=len(arcs)
    mat=coo_matrix((np.r_[np.ones(m),-np.ones(m)],(np.r_[u,v],np.tile(np.arange(m),2))),
                   shape=(dst+1,m)).tocsr()
    rhs=np.zeros(dst+1)
    rhs[src]=11
    rhs[dst]=-11
    opt=linprog(cost,A_eq=mat,b_eq=rhs,bounds=(0,1),method='highs-ds')
    if not opt.success:return
    if np.max(abs(opt.x-opt.x.round()))>1e-6:raise ValueError('Nonintegral occupancy')
    starts=[]
    links={}
    for k in np.flatnonzero(opt.x>.5):
        if u[k]==src:starts.append(int(v[k]//2))
        elif v[k]!=dst and u[k]%2:links[int(u[k]//2)]=int(v[k]//2)
    if len(starts)!=11:raise ValueError('Missing source paths')
    nodes=np.full((len(obs),11),-1,int)
    path=np.empty((len(obs),11,2))
    for j,key in enumerate(sorted(starts)):
        while True:
            i=int(offsets.searchsorted(key,side='right')-1)
            k=key-offsets[i]
            nodes[i,j]=k
            path[i,j]=obs[i][0][k]
            if key not in links:break
            key=links[key]
        live=np.flatnonzero(nodes[:,j]>=0)
        if live[0]!=0 or live[-1]!=len(obs)-1:raise ValueError('Incomplete path')
        for d in range(2):path[:,j,d]=np.interp(np.arange(len(obs)),live,path[live,j,d])
    return path,nodes


def scans(rows,radar,a,b,team,alternate=None,shift=None):
    from .state_hud import read
    results=[]
    for i in range(a,b):
        views=[]
        for raw,colors,delta in ((rows,radar,0),(alternate,[1,0],shift)):
            if raw is None:continue
            d=read(raw,i,colors)
            pts=d[(d[:,2]==team)&(d[:,3]>=220)][:,[0,1,3,4]]
            pts[:,:2]=pts[:,:2]/METRES+delta
            views.append(pts.round(3).tolist())
        results.append(views)
    return results


def deep(pts,direction):
    return ((pts[...,0]-111*METRES[0])*direction>60*METRES[0]) & (abs(pts[...,1]-64*METRES[1])<12)


def windows(fs):
    from .continuous_replay import shots
    from itertools import groupby
    for start,stop in shots(fs):
        if stop-start<25:continue
        pos=np.array([[p[1:3] for key in ('team','other') for p in f[key]] for f in fs[start:stop]])*METRES
        for direction in (-1,1):
            absent=~deep(pos,direction).any(1)
            for missing,g in groupby(range(len(pos)),key=absent.__getitem__):
                if not missing:continue
                group=list(g)
                if len(group)<25:continue
                if len(pos)<=120:
                    yield start,stop,stop,direction,False
                    break
                a,b=group[0]-8,group[-1]+12
                if a<0 or b>len(pos) or b-a>225:continue
                yield start+a,start+b,stop,direction,True


def consensus(proof,direction):
    hits=[]
    for i,views in enumerate(proof):
        q=np.array(views[0]).reshape(-1,4)[:,:2]*METRES
        pts=q[deep(q,direction)]
        if len(pts)==1:hits.append((i,pts[0]))
    if len(hits)<.72*len(proof):return False
    if hits[0][0]>3 or len(proof)-hits[-1][0]>5:return False
    return all(b-a<=5 and np.linalg.norm(q-p)<=2.2*(b-a)
               for (a,p),(b,q) in zip(hits,hits[1:]))


def residual(path,proof,view):
    result=[]
    for xy,views in zip(path,proof):
        if len(views)<=view or len(views[view])<3:continue
        dots=np.array(views[view])[:,:2]*METRES
        cost=cdist(xy,dots)
        result.append(len(pairs(cost,1.65)))
    return sum(result)


def solve(frames,side,proof,direction,lock):
    if not consensus(proof,direction):return
    obs=observations(frames,side,proof)
    old=np.array([v[0][:11] for v in obs])
    if (~deep(old,direction).any(1)).sum()<25:return
    for xy,score,q,support in obs:
        prior=deep(xy,direction)&(support[:,0]>0)
        if prior.sum()==1:score[prior]+=12
        score[np.isin(q,[1,3,4])]+=12
        score[:11]+=support[:11].sum(1)*5
    fit=route(obs,lock)
    if not fit:return
    path,nodes=fit
    regularize(path,nodes)
    if not protected(obs,path,nodes):return
    if deep(path,direction).sum(0).max()<.95*len(path):return
    def fast(p):
        return (np.linalg.norm(np.diff(p,axis=0),axis=2)>2.1).sum()
    if fast(path)>fast(old):return
    gains=[residual(path,proof,v)-residual(old,proof,v) for v in range(2)]
    if gains[0]<.35*len(path) or gains[1]<.05*len(path):return
    return path,nodes,gains


def protected(obs,path,nodes):
    """Reject loss of isolated observations, even if aggregate agreement rises."""
    for i,((xy,_,q,support),mapping) in enumerate(zip(obs,nodes)):
        for j in range(11):
            if j in mapping or q[j] not in (1,3,4):continue
            if support[j].sum()==2:return False
            # A duplicated track may briefly diverge. Require another path
            # nearby over the surrounding half second as well as a hard cap.
            dist=[np.linalg.norm(path[t]-obs[t][0][j],axis=1).min()
                  for t in range(max(0,i-1),min(len(path),i+2))]
            # Transferred positions have an extra registration error. Only
            # allow the wider tolerance when neither HUD confirms them.
            transfer=q[j]==3 and not support[j].any()
            if max(dist)>5 or (not transfer and np.median(dist)>3):return False
    return True


def regularize(path,nodes):
    free=(nodes<0)|(nodes>=11)
    for _ in range(2):
        middle=path[1:-1]
        shift=(path[:-2]+path[2:]-2*middle)*.2
        middle[free[1:-1]]+=shift[free[1:-1]]
    for _ in range(6):
        # Keep close crossings apart using only interpolated positions.
        delta=path[:,:,None]-path[:,None,:]
        diff=np.diff(delta,axis=0)
        t=np.clip(-(delta[:-1]*diff).sum(-1)/np.maximum((diff**2).sum(-1),1e-8),0,1)
        offset=delta[:-1]+t[...,None]*diff
        distance=np.linalg.norm(offset,axis=-1)
        changed=False
        for i,j,k in zip(*np.where(np.triu(distance<.67,k=1))):
            v=offset[i,j,k]/max(distance[i,j,k],1e-6)
            for h,weight in [(i,1-t[i,j,k]),(i+1,t[i,j,k])]:
                for idx,sign in ((j,1),(k,-1)):
                    if nodes[h,idx]>=0:continue
                    path[h,idx]+=sign*v*weight*(.67-distance[i,j,k])*.42
                    changed=True
        if not changed:break


def find(fs,rows,radar,alternate,shift):
    if radar is None or alternate is None:return
    for a,b,stop,direction,lock in windows(fs):
        for s,side in enumerate(('team','other')):
            proof=scans(rows,radar,a,b,s,alternate,shift)
            fit=solve(fs[a:b],side,proof,direction,lock)
            if fit:yield a,b,stop,direction,lock,side,proof,fit


def original(f):
    if 'occupancy_prior' not in f:return f
    row=f.copy()
    side,players,motion=row.pop('occupancy_prior')
    row[side]=players
    row.pop('occupancy_nodes')
    row.pop('occupancy',None)
    if motion is None:row.pop('motion30',None)
    else:row['motion30']=motion
    return row


def apply(fs,a,b,stop,direction,lock,side,proof,fit,stats):
    """Keep the endpoint permutation until the shot resets anonymous slots."""
    from .state_motion import measure
    path,nodes,gains=fit
    offset=11 if side=='other' else 0
    if any('occupancy_prior' in f for f in fs[a:stop]):return False
    if lock and (list(nodes[0])!=list(range(11)) or sorted(nodes[-1])!=list(range(11))):return False
    if not lock and b!=stop:return False
    trial=[]
    for i,f in enumerate(fs[a:stop]):
        mapping=nodes[min(i,b-a-1)].tolist()
        following=nodes[min(i+1,b-a-1)].tolist()
        players=[]
        curves={k-offset:v for k,v in f.get('motion30',())}
        motion=[[k+offset,v] for k,v in curves.items() if not 0<=k<11]
        for j,k in enumerate(mapping):
            if 0<=k<11:
                p=f[side][k].copy()
                if p[0]==-100-k:p[0]=-100-j
                if k==following[j] and k in curves:motion.append([offset+j,curves[k]])
            else:
                p=[-100-j,*(path[i,j]/METRES).round(3).tolist(),6,a]
            players.append(p)
        if len(set(p[0] for p in players))!=11:return False
        row=dict(f,occupancy_prior=[side,f[side],f.get('motion30')],occupancy_nodes=mapping)
        row[side]=players
        if 'motion30' in f:row['motion30']=motion
        trial.append(row)
    trial[0]['occupancy']=[b,stop,direction,lock,side,proof]
    before=measure(fs[a:stop])
    after=measure(trial)
    if after['player_jumps'] or after['overlap']>before['overlap']:return False
    fs[a:stop]=trial
    stats['occupancy_estimates']+=int(((nodes<0)|(nodes>=11)).sum())
    stats['occupancy_primary_gain']+=gains[0]
    stats['occupancy_peer_gain']+=gains[1]
    return True


def recover(fs,rows,radar,alternate,shift,stats):
    for case in list(find(fs,rows,radar,alternate,shift)):
        apply(fs,*case,stats)


def restore_and_check(frames):
    from collections import Counter
    base=[original(f) for f in frames]
    replay=base.copy()
    allowed=set(windows(base))
    for a,f in enumerate(frames):
        if 'occupancy' not in f:continue
        b,stop,direction,lock,side,proof=f['occupancy']
        assert (a,b,stop,direction,lock) in allowed and side in ('team','other')
        assert len(proof)==b-a and all(len(views)==2 for views in proof)
        assert all(2<=x<=220 and -1<=y<=129 and 220<=q<=255 and 3<=h<=5
                   for views in proof for scan in views for x,y,q,h in scan)
        fit=solve(base[a:b],side,proof,direction,lock)
        assert fit and apply(replay,a,b,stop,direction,lock,side,proof,fit,Counter())
    assert replay==frames
    assert not any('occupancy_nodes' in f or 'occupancy' in f for f in base)
    return base
