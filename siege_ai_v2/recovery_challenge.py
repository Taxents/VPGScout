"""Challenge an isolated radar excursion with a dense camera path.

The ground projection, even of a well detected ball, is unsafe during a
flight. Require fixed measured ends, a smooth replacement seen through the
intervening camera samples and no evidence for the disputed location.
An accepted path remains a reconstruction with its raw measurements intact.
"""
from collections import Counter,defaultdict
from math import dist
import numpy as np
from .continuous_replay import shots
from .scouting_actions import xy,DIRECT,position
from .recovery_rebound import protected,evidence,setup,path
from .recovery_routes import encode


def windows(frames):
    for lo,hi in shots(frames,True):
        if hi-lo<5:continue
        pos=np.asarray([xy(f["ball"]) for f in frames[lo:hi]])
        v=np.diff(pos,axis=0)
        speed=np.linalg.norm(v,axis=1)
        bend=np.linalg.norm(np.diff(v,axis=0),axis=1)
        hot=np.flatnonzero((bend>=3.6)&(np.maximum(speed[1:],speed[:-1])>=4.0))+lo+1
        ranges=set()
        for t in hot:
            t=int(t)
            if protected(frames[t]):continue
            def anchor(sign):
                edge=None
                for j in range(1,16):
                    i=t+j*sign
                    if not lo<=i<hi or protected(frames[i]):break
                    if frames[i]["ball"][2]==4:
                        edge=i
                        if j>=2:break
                return edge
            a,b=anchor(-1),anchor(1)
            if a is None or b is None or not 4<=b-a<=23:continue
            if not any(f["ball"][2] in (1,3) for f in frames[a+1:b]):continue
            ranges.add((a,b))
        yield from sorted(ranges,key=lambda ab:(ab[0],ab[0]-ab[1]))


def candidates(prior,train):
    rows=[]
    for i,group in enumerate(train):
        options=[(prior[i],"source")]
        if 0<i<len(train)-1:
            for pt,q,d in sorted(group,key=lambda v:abs(v[-1])-.7*v[1]):
                if q<.43 or min(dist(pt,z) for z,_ in options)<.42:continue
                options.append((np.asarray(pt),"pixel"))
                if len(options)>=5:break
        row=[]
        for pt,kind in options:
            image=sum(max((q*max(0.,1-dist(pt,v)/(1.1+abs(dx)*1.25)) for v,q,d in group if d==dx),
                          default=0.) for dx in (-1,0,1))
            row.append((pt,kind,1.42*image+.08*(kind=="source")))
        rows.append(row)
    return rows


def check(track,images,use):
    # Offsets 2,3 were excluded at path construction. A penalty spot or
    # a single bright boot cannot be the sole witness to a new trajectory.
    frames=set()
    covered=set()
    strong=set()
    for j,pts in images:
        i,r=divmod(j,5)
        if r not in (2,3) or not (i in use or i+1 in use):continue
        frames.add(j)
        where=track[i]*(1-r/5)+track[i+1]*(r/5)
        for x,y,q,body,spot in pts:
            if spot or q<.8 or dist((x,y),where)>1.35:continue
            covered.add(j)
            if not body or q>=.965:strong.add(j)
    return [len(covered),len(strong),len(frames)]


def solve(fs,proof):
    a,b=proof["first"],proof["last"]
    train,_=setup(fs,proof)
    if fs[a]["ball"][2]!=4 or fs[b]["ball"][2]!=4:return
    old=np.array([xy(v["ball"]) for v in fs[a:b+1]])
    opts=candidates(old,train)
    best=path(opts,[False]*len(opts))
    if not best:return
    track,nodes=best
    delta=np.linalg.norm(old-track,axis=1)
    if delta.max()<3.25:return
    disputed={i for i in range(1,b-a) if delta[i]>=2.25}
    hud=[i for i in disputed if fs[a+i]["ball"][2] in (1,3)]
    if not hud:return
    if not len(disputed)>=2 or len(nodes)<.65*len(old):return
    # Do not silently displace a confirmed intervening strike or a flight.
    if any(max((q for p,q,j in train[i] if abs(j)<=1 and dist(p,old[i])<1.6),
               default=0.)>.54 for i in hud):return
    before=check(old,proof["views"],disputed)
    after=check(track,proof["views"],disputed)
    total=2*len({j for i in disputed for j in (i,i-1)})
    if after[0]<max(4,.62*total,before[0]+4) or after[1]<max(3,before[1]+2):return
    old_v=np.diff(old,axis=0)
    v=np.diff(track,axis=0)
    curve=lambda x:float(np.linalg.norm(np.diff(x,axis=0),axis=1).sum())
    if curve(v)>curve(old_v)-4 or np.max(np.linalg.norm(v,axis=1))>5.85:return
    if np.linalg.norm(v,axis=1).sum()>np.linalg.norm(old_v,axis=1).sum()-1.6:return
    if any(min(dist(track[i],position(fs[a+i],k)) for k in range(22))>3.5 for i in hud):
        # A free-running ball may be a genuine shot. Require nearby feet
        # on disputed HUD frames rather than flatten a potential cross.
        return
    chosen={i:kind for i,p,kind,q in nodes}
    fixes={a+i:[*encode(p),6] for i,p in enumerate(track) if 0<i<b-a and delta[i]>.04}
    exact=[a+i for i in range(1,b-a) if a+i in fixes and chosen.get(i)=="pixel"
           and any(j==0 and q>=.46 and dist(pt,track[i])<.15 for pt,q,j in train[i])]
    return fixes,dict(before=before,after=after,radar=len(hud),observed=exact)


def apply(fs,proof,result):
    fixes,checks=result
    a,b=proof["first"],proof["last"]
    for t in range(a,b+1):
        f=fs[t].copy()
        if "challenge_prior" in f:raise ValueError("overlapping camera challenges")
        f["challenge_prior"]={k:f[k] for k in ("ball","motion30") if k in f}
        if t==a:
            f["challenge_proof"]=proof
            f["challenge_check"]=checks
        if t in fixes:f["ball"]=fixes[t]
        if t in checks["observed"]:f["challenge_pixel"]=True
        if (t in fixes or t+1 in fixes) and "motion30" in f:
            f["motion30"]=[r for r in f["motion30"] if r[0]!=22]
        fs[t]=f


def recover(fs,rows,model):
    stats=Counter()
    for a,b in windows(fs):
        if any("challenge_prior" in f for f in fs[a:b+1]):continue
        obs=evidence(fs,rows,model,a,b,defaultdict(list),None)
        if not obs:continue
        stats["checked"]+=1
        result=solve(fs,obs)
        if not result:continue
        fixes,checks=result
        stats.update(accepted=1,ticks=len(fixes),radar=checks["radar"],
                     before=checks["before"][0],after=checks["after"][0])
        apply(fs,obs,result)
    return stats


def restore_and_check(frames):
    keys=("challenge_prior","challenge_proof","challenge_check","challenge_pixel")
    if not any(any(key in f for key in keys) for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "challenge_proof" in f:
            if f["challenge_proof"]["first"]!=t:raise ValueError("unbound challenge")
            proofs.append(f["challenge_proof"])
        if any(key in f for key in keys):
            f=f.copy()
            prior=f.pop("challenge_prior",{})
            if set(prior)-{"ball","motion30"} or "ball" not in prior:raise ValueError("missing prior")
            for k in ("ball","motion30",*keys):f.pop(k,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        result=solve(replay,proof)
        if not result:raise ValueError("unsupported challenge")
        apply(replay,proof,result)
    if replay!=frames:raise ValueError("modified challenge")
    return base
