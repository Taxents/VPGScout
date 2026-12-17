"""Out-of-group estimates of missing anonymous players.

A track's own measurements after a left anchor (or before a right anchor)
are *absent* from every feature. Both directions use the observed moves of
other participants. Estimates and empty guides never become new evidence.
"""
from functools import lru_cache
from pathlib import Path
import math
import numpy as np
from .scouting_actions import DIRECT,SIDES
from .state_geometry import METRES,ORIGIN

WEIGHTS=Path(__file__).with_name("models")/"recovery-context-v1.npz"
BUCKETS=np.array([3,6,9,12,18,24,36])
LOOKBACK=6


def extract(fs):
    x=np.full((len(fs),23,2),np.nan,dtype=np.float32)
    camera=np.zeros((len(fs),22),bool)
    ids=np.zeros((len(fs),22),np.int64)
    phase=np.zeros(len(fs),np.int8)
    for t,f in enumerate(fs):
        if not f["live"]:continue
        for k,side in enumerate(SIDES):
            for j,p in enumerate(f[side]):
                i=k*11+j
                if p[3] in DIRECT and i not in f.get("track_dispute",()):
                    x[t,i]=p[1:3]
                    camera[t,i]=p[3]==4
                ids[t,i]=p[4] if len(p)>4 else -1
        if f["ball"][2] in DIRECT:x[t,22]=f["ball"][:2]
        phase[t]=int(bool(f.get("stop") or f.get("review_phase")))
    cut=np.cumsum([not f["live"] or f.get("cut",False) or f.get("stop",False) for f in fs])
    x=(x-ORIGIN.astype(np.float32))*METRES.astype(np.float32)
    return x,camera,ids,cut,phase


def magnitude(v):
    return np.sqrt(np.sum(v*v,axis=-1))


def bounded(v,maximum):
    return v*np.minimum(1.,maximum/np.maximum(.001,magnitude(v)))[...,None]


def features(state,a,b,j,*,rng=None):
    """Vectorised history, relative position and team context, in metres."""
    x,is_camera,ids,cut,phase=state
    h=np.abs(b-a).astype(np.float32)
    direct=np.sign(b-a)
    q=a[:,None]-np.arange(LOOKBACK+1)*direct[:,None]
    safe=q.clip(0,len(x)-1)
    history=x[safe,j[:,None]]
    base=history[:,0]
    valid=np.isfinite(history[:,:,0])&(q==safe)&(cut[safe]==cut[a,None])
    ok=np.isfinite(base[:,0])&(cut[a]==cut[b])&(h>=1)&(h<=BUCKETS[-1])
    if rng is not None:
        # Simulate incomplete context and intermittent observations behind
        # the reference point. The target's own position is never restored.
        valid[:,1:]&=rng.random(valid[:,1:].shape)>rng.uniform(0.,.55,(len(h),1))
    seen=valid[:,1:]
    dt=np.arange(1,LOOKBACK+1,dtype=np.float32)
    delta=np.where(seen[:,:,None],base[:,None]-history[:,1:],0.)
    velocity=delta/dt[None,:,None]
    speed=magnitude(velocity)
    ok&=(np.max(speed,axis=1)<2.32)&(seen.sum(1)>=1)
    recent=velocity[np.arange(len(j)),np.argmax(seen,axis=1)]
    def slope(w):
        s=(seen*w)[...,None]
        return (velocity*s).sum(1)/np.maximum(.001,s.sum(1))
    mid=slope(np.array([1.,2.,2.,1.,.25,.1],np.float32))
    long=slope(dt**1.25)
    noise=(magnitude(velocity-long[:,None])*seen).sum(1)/np.maximum(1,seen.sum(1))
    # Peer motion is permutation-invariant and masks the target in both
    # snapshots, even when the evaluator retained its truth for scoring.
    pos=x[a,:22].copy()
    end=x[b,:22].copy()
    row=np.arange(len(j))
    pos[row,j]=np.nan
    end[row,j]=np.nan
    others=np.arange(22)[None,:]//11==j[:,None]//11
    rel=pos-base[:,None]
    distance=magnitude(rel)
    motion=end-pos
    shared=np.isfinite(motion[:,:,0])&(magnitude(motion)<2.1*h[:,None]+.5)
    if rng is not None:
        shared&=rng.random(shared.shape)>rng.choice([0.,.2,.5,.85,1.],size=(len(j),1),
                                                   p=[.43,.22,.16,.12,.07])
    motion=np.nan_to_num(motion)
    near=np.where(shared,1./(1.+(distance/12.)**2),0.)
    def group(part,weight):
        w=(part*weight).astype(np.float32)
        total=w.sum(1)
        w=w/np.maximum(.1,total)[:,None]
        drift=(motion*w[:,:,None]).sum(1)
        spread=(magnitude(motion-drift[:,None])*w).sum(1)
        return drift,total,spread
    team,tw,ts=group(others,near)
    opponent,ow,os=group(~others,near)
    shape,n,ss=group(others,shared)
    ball0=x[a,22]-base
    ball1=x[b,22]-base
    haveball=np.isfinite(ball0[:,0])&np.isfinite(ball1[:,0])
    if rng is not None:haveball&=rng.random(len(h))>.2
    ball=np.where(haveball[:,None],ball1-ball0,0.)
    ball=bounded(ball,1.55*h)
    pull=bounded(np.nan_to_num(ball0),np.ones(len(h),np.float32))
    history_count=seen.sum(1)
    def dot(v,w):return (v*w).sum(1)
    loc=base-[52.5,34.]
    hn=np.sqrt(h)
    candidates=np.stack([np.zeros_like(mid),recent*h[:,None],mid*h[:,None],long*h[:,None],
                         team,opponent,shape,ball,pull*h[:,None]*.6],axis=1)
    candidates=bounded(candidates,h[:,None]*1.7)
    values=[h/24.,hn/5.,direct,history_count/6.,np.argmax(seen,axis=1)/6.,
            magnitude(recent),magnitude(mid),magnitude(long),magnitude(recent-long),noise,
            np.abs(loc[:,0])/53.,np.abs(loc[:,1])/34.,np.minimum(np.abs(base[:,0]-11),
            np.abs(base[:,0]-94))/30.,is_camera[a,j],phase[a],phase[b],haveball,
            np.minimum(1.,np.nan_to_num(magnitude(ball0),nan=80.)/30.),dot(pull,mid),
            tw/4.,ow/4.,n/10.,ts/h,os/h,ss/h,magnitude(team)/h,magnitude(opponent)/h,
            magnitude(shape)/h,magnitude(team-opponent)/h,dot(mid,team)/h,dot(mid,opponent)/h,
            dot(mid,shape)/h,dot(mid,ball)/h,dot(mid,long),dot(team,opponent)/h**2,
            np.abs(mid[:,0]),np.abs(mid[:,1]),loc[:,0]*mid[:,0]/53.,loc[:,1]*mid[:,1]/34.]
    return np.nan_to_num(np.column_stack(values).astype(np.float32)),candidates.astype(np.float32),ok


@lru_cache(maxsize=2)
def parameters(path,stamp):
    with np.load(path,allow_pickle=False) as data:
        if int(data["schema"])!=1 or not np.array_equal(data["buckets"],BUCKETS):
            raise ValueError("unrecognised player context model")
        return {k:v for k,v in data.items() if k.startswith(("head","test","bound"))}


def predict(data,fixture,values,choices,horizons):
    heads=[k[4:] for k in data if k.startswith("test")]
    excluded=[h for h in heads if fixture in data["test"+h]]
    estimates=[]
    radii=[]
    for group in excluded or heads:
        h=values
        for i in range(3):
            prefix=f"head{group}_{i}"
            h=h@data[prefix+"w"].T+data[prefix+"b"]
            if i<2:h=np.maximum(0.,h)
        logits=h[:,:-1]
        scores=np.exp(logits-np.max(logits,axis=1,keepdims=True))
        w=scores/np.maximum(scores.sum(1,keepdims=True),.0001)
        estimates.append((choices*w[:,:,None]).sum(1))
        r=np.logaddexp(0,h[:,-1])*(.55+.47*horizons)
        radii.append(r+data["bound"+group][np.searchsorted(BUCKETS,horizons)])
    mean=np.mean(estimates,axis=0)
    uncertainty=np.max(np.stack(radii)+magnitude(np.stack(estimates)-mean[None]),axis=0)
    if not np.isfinite(mean).all() or not np.isfinite(uncertainty).all():
        raise ValueError("invalid player context prediction")
    return mean,np.maximum(.35,uncertainty)


def targets(fs,state):
    """One or two direct anchor histories in this shot for each open guide."""
    from .continuous_replay import shots
    x=state[0]
    for lo,hi in shots(fs):
        observed=np.isfinite(x[lo:hi,:22,0])
        for slot in range(22):
            direct=np.flatnonzero(observed[:,slot])+lo
            if len(direct)<2:continue
            key=SIDES[slot//11]
            for t in range(lo,hi):
                f=fs[t]
                if (f[key][slot%11][3]!=7 or f.get("review_phase") in ("foul_closeup","post_goal")
                        or f.get("stop") or slot in f.get("track_dispute",())):continue
                k=int(np.searchsorted(direct,t))
                for i in (k-1,k):
                    if not 0<=i<len(direct):continue
                    a=int(direct[i])
                    if abs(a-t)>BUCKETS[-1]:continue
                    if state[3][a]!=state[3][t]:continue
                    if any(slot in fs[u].get("track_dispute",()) or fs[u].get("review_phase")
                           in ("foul_closeup","post_goal") for u in range(min(t,a),max(t,a)+1)):continue
                    yield a,t,slot


def forecasts(fs,fixture,path=WEIGHTS):
    from collections import defaultdict
    state=extract(fs)
    requests=np.array(list(targets(fs,state)),int)
    if not requests.size:return {}
    params=parameters(path,path.stat().st_mtime_ns)
    a,t,j=requests.T
    z,h,valid=features(state,a,t,j)
    delta,radius=predict(params,fixture,z,h,np.abs(t-a))
    pos=state[0][a,j]+delta
    candidates=defaultdict(list)
    for i in np.flatnonzero(valid):
        if radius[i]>6. or not (-.8<=pos[i,0]<=105.8 and -.8<=pos[i,1]<=68.8):continue
        # A two-point personal history can turn uncertain when no other
        # body supports the motion. Suppress those isolated predictions.
        if z[i,3]<.33 and z[i,21]<.29:continue
        candidates[(int(t[i]),int(j[i]))].append((int(a[i]),pos[i],float(radius[i])))
    out={}
    for key,options in candidates.items():
        anchors=[v[0] for v in options]
        estimates=np.array([v[1] for v in options])
        bounds=np.array([v[2] for v in options])
        if len(anchors)>1 and math.dist(*estimates)>bounds.sum():continue
        mean=np.average(estimates,weights=1/bounds**2,axis=0)
        # Do not multiply probabilities from two histories of the same
        # track. Pay explicitly for any movement away from a single fit.
        upper=float(np.min(bounds+magnitude(estimates-mean)))
        if upper<=6.:out[key]=(mean,upper,anchors)
    return out


def optimize(base,positions,radius,head,tail):
    """Smooth the proposed block while keeping both neighbours immutable."""
    n=len(positions)
    seq=np.vstack((base[0],positions,base[-1]))
    weights=1./np.maximum(.7,radius)
    A=np.diag(weights+.04)
    rhs=weights[:,None]*positions+.04*base[1:-1]
    deriv=np.diff(np.eye(n+2),n=2,axis=0)
    if not head:deriv=deriv[1:]
    if not tail:deriv=deriv[:-1]
    if len(deriv):
        reg=.48*deriv.T@deriv
        A+=reg[1:-1,1:-1]
        rhs-=reg[1:-1][:,[0,-1]]@seq[[0,-1]]
    seq[1:-1]=np.linalg.solve(A,rhs)
    active=slice(0 if head else 1,None if tail else -1)
    if np.max(magnitude(np.diff(seq[active],axis=0)),initial=0)>2.94:return
    if np.max(magnitude(seq[1:-1]-positions))>1.75:return
    return seq[1:-1]


def point(f,j):
    return f[SIDES[j//11]][j%11]


def swept(fs,first,slot,proposed):
    """Limit speed and reject any new same-side overlap at all 30 Hz steps."""
    from .scouting_actions import position
    selected=list(range(slot//11*11,slot//11*11+11))
    selected.remove(slot)
    last=first+len(proposed)
    for t in range(max(first-1,0),min(last,len(fs)-1)):
        f,g=fs[t:t+2]
        if not (f["live"] and g["live"]) or g["cut"]:continue
        start=np.array([position(f,i)for i in [*selected,slot]])
        end=np.array([position(g,i)for i in [*selected,slot]])
        s=np.arange(6)[:,None,None]/5.
        old=start+(end-start)*s
        for i,coords in f.get("motion30",()):
            if i==slot:old[1:5,-1]=(np.array(coords)-ORIGIN)*METRES
            elif i in selected:old[1:5,selected.index(i)]=(np.array(coords)-ORIGIN)*METRES
        prev=proposed[t-first] if first<=t<last else start[-1]
        nex=proposed[t+1-first] if first<=t+1<last else end[-1]
        line=prev+(nex-prev)*s
        rival=old[:,:-1]
        if np.any(magnitude(line-rival)<np.minimum(.55,magnitude(old[:,[-1]]-rival))-.0001):return False
    return True


def schedule(fs,fixture,path=WEIGHTS):
    from collections import defaultdict
    from .recovery_phases import clusters
    proposals=forecasts(fs,fixture,path)
    by_slot=defaultdict(list)
    for (t,j),values in proposals.items():by_slot[j].append(t)
    for slot,times in sorted(by_slot.items()):
        for group in clusters(times,1):
            # A contiguous run in the table can still contain a shot cut.
            boundaries=[group[0]]+[t for t in group[1:] if fs[t]["cut"]]+[group[-1]+1]
            for a,b in zip(boundaries,boundaries[1:]):
                rows=[proposals[t,slot] for t in range(a,b)]
                pos=np.array([p[0] for p in rows])
                bounds=np.array([p[1] for p in rows])
                head=a>0 and fs[a-1]["live"] and not fs[a]["cut"]
                tail=b<len(fs) and fs[b]["live"] and not fs[b]["cut"]
                old=np.array([point(fs[t],slot)[1:3] for t in range(a-int(head),b+int(tail))])
                old=(old-ORIGIN)*METRES
                if not head:old=np.vstack((old[0],old))
                if not tail:old=np.vstack((old,old[-1]))
                new=optimize(old,pos,bounds,head,tail)
                if new is None:continue
                coords=(new/METRES+ORIGIN).round(3)
                actual=(coords-ORIGIN)*METRES
                if not swept(fs,a,slot,actual):continue
                bounds+=magnitude(actual-pos)
                if bounds.max()>6.85:continue
                yield a,slot,coords.tolist(),bounds.round(3).tolist(),[p[2] for p in rows]


PROOF=("context_prior","context_bounds","context_model")
FIELDS=("team","other","reset_flow","reset_link","motion30")


def recover(fs,fixture,path=WEIGHTS):
    from collections import Counter
    from .state_reset_links import solve
    import hashlib
    stats=Counter()
    changed=set()
    def edit(t):
        if t not in changed:
            f=fs[t].copy()
            f["context_prior"]={k:f[k] for k in FIELDS if k in f}
            fs[t]=f
            changed.add(t)
        return fs[t]
    for a,j,coords,bounds,anchors in schedule(fs,fixture,path):
        side=SIDES[j//11]
        for k,(p,r,obs) in enumerate(zip(coords,bounds,anchors)):
            t=a+k
            f=edit(t)
            old=f[side][j%11]
            if old[3]!=7:raise ValueError("context would replace a supported player")
            f[side]=f[side].copy()
            source=6 if r<=2.4 else 7
            f[side][j%11]=[old[0],*p,source,*old[4:]]
            f.setdefault("context_bounds",[]).append([j,r,obs])
            stats["bounded" if source==6 else "guides"]+=1
            if len(obs)==2:stats["two_sided"]+=1
            for u in (t-1,t):
                if u<0 or u<t and f["cut"]:continue
                if any(i==j for i,_ in fs[u].get("motion30",())):
                    edit(u)["motion30"]=[z for z in fs[u]["motion30"] if z[0]!=j]
    if not changed:return stats
    # A reset retains its original hard boundary. Re-evaluate only existing
    # motion links whose two-frame neighbourhood was affected.
    for t in sorted({i+d for i in changed for d in (-1,0,1,2) if 0<i+d<len(fs)}):
        if not fs[t].get("reset_flow"):continue
        f=edit(t)
        link=solve(fs,t,f["reset_flow"])
        if link:f["reset_link"]=link
        else:
            f.pop("reset_link",None)
            f.pop("reset_flow",None)
    stats["affected_frames"]=len(changed)
    fs[min(changed)]["context_model"]=[int(fixture),hashlib.sha256(path.read_bytes()).hexdigest()]
    return stats


def restore_and_check(frames):
    if not any(any(key in f for key in PROOF) for f in frames):return frames
    base=[]
    specs=[]
    for f in frames:
        if "context_model" in f:specs.append(f["context_model"])
        if any(k in f for k in PROOF):
            f=f.copy()
            prior=f.pop("context_prior",{})
            if not all(k in prior for k in SIDES) or set(prior)-set(FIELDS):
                raise ValueError("missing context prior")
            for key in FIELDS+PROOF:f.pop(key,None)
            f.update(prior)
        base.append(f)
    if len(specs)!=1 or len(specs[0])!=2:raise ValueError("unbound context model")
    replay=base.copy()
    recover(replay,specs[0][0])
    if replay!=frames:raise ValueError("altered player estimates")
    return base
