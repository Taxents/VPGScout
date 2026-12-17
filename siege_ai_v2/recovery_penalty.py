"""Reconstruct the front-facing penalty camera as a distinct observation.

Require a stable crossbar, both posts, a ball located on the spot and an
unambiguous pitch end. Fit a two-segment return only when the image sequence
and the following pitch camera agree. A return does not identify a keeper
touch or distinguish a save from a post. The kick is separate from controls.
"""
from collections import Counter
import math
import numpy as np
from .recovery_phases import clusters
from .recovery_routes import encode
from .scouting_actions import xy,DIRECT,SIDES


def proposals(fs,rows):
    group={r["t"]:r["goal"] for r in rows if r.get("goal") and fs[r["t"]]["live"]}
    for samples in clusters(group,2):
        a,b=samples[0],samples[-1]
        if len(samples)<12 or b-a>138 or not 1<=a<=b<len(fs)-1:continue
        if not (fs[a]["cut"] or not fs[a-1]["live"]):continue
        if not (fs[b+1]["cut"] or not fs[b+1]["live"]):continue
        yield dict(first=a,last=b,views=[[t,*group[t]] for t in samples])


def posts(view):
    t,l,r,y,pts=view
    w=r-l
    if not (182<w<550 and abs((l+r)/2-640)<=15 and 80<=y<=420 and len(pts)<=24):
        raise ValueError("unbound penalty view")
    for x,z,p,h,n in pts:
        if not (0<x<1280 and y<z<720 and 0<p<25 and 0<h<25 and n>0):
            raise ValueError("invalid penalty observation")
        # Work in goal widths to remove the zoom.
        yield (x-(l+r)*.5)/w,(z-y)/w,n/(w*w)


def stationary(view):
    return any(abs(u)<.038 and .515<v<.71 and size>.00035 for u,v,size in posts(view))


def direction(fs,a,t):
    votes=Counter()
    for f in fs[a:t+1]:
        if f["ball"][2] not in DIRECT:continue
        for sign,x in ((-1,11),(1,94)):
            if math.dist(xy(f["ball"]),(x,34))<=2.4:votes[sign]+=1
    if len(votes)!=1 or max(votes.values())<4:return
    sign=next(iter(votes))
    keeper=sum(any(p[3] in DIRECT and math.dist(xy(p[1:]),(0 if sign<0 else 105,34))<3.6
                   for side in SIDES for p in f[side]) for f in fs[a:t+1])
    if keeper>=3:return sign


def returns(fs,views,release,b,sign):
    if not (3<=b-release<=12 and fs[b+1]["live"] and fs[b+1]["cut"]
            and fs[b+1]["ball"][2] in DIRECT and fs[b+1].get("camera_pose")):return
    z0=0 if sign<0 else 105
    end=np.array(xy(fs[b+1]["ball"]))
    if not 2.8<abs(end[0]-z0)<17 or abs(end[1]-34)>14:return
    balls={}
    for view in views:
        t=view[0]
        if t<=release:continue
        balls[t]=[(u,v,size) for u,v,size in posts(view) if abs(u)<.95 and .14<v<.64
                  and .00035<=size<=.00145]
    candidates=[]
    for when in range(release+2,min(b-1,release+5)):
        for u,v,size in balls.get(when,()):
            if not .145<=abs(u)<=.53 or not .17<v<.36:continue
            if sign*u*(end[1]-34)>=0:continue
            hit=np.array([z0-sign*.6,34+sign*u*7.32])
            # Confirm outbound motion independently of the visible impact.
            out=[]
            for t in range(when+1,b+1):
                expected=hit+(end-hit)*(t-when)/(b+1-when)
                choices=[]
                for x,y,q in balls.get(t,()):
                    if not .30<y<.56:continue
                    lateral=34+sign*x*7.32*(1-.025*abs(expected[0]-z0))
                    choices.append((abs(lateral-expected[1]),lateral))
                if choices and min(choices)[0]<1.45:out.append((t,*min(choices)))
            if len(out)<2 or max(x[2] for x in out)-min(x[2] for x in out)<1.1:continue
            # A kick must have an intervening point travelling towards the same post.
            inward=[(t,x) for t in range(release+1,when) for x,y,q in balls.get(t,())
                    if 0<x/u<1.12 and .22<y<.55 and abs(x-u*(t-release)/(when-release))<.095]
            if not inward:continue
            score=len(out)+.55*len(inward)-sum(x[1] for x in out)*.45
            candidates.append((score,when,hit,out,inward))
    if not candidates:return
    candidates.sort(key=lambda c:-c[0])
    best=candidates[0]
    if any(v[0]>best[0]-.38 and np.linalg.norm(v[2]-best[2])>.9 for v in candidates[1:]):return
    _,when,hit,out,inward=best
    return dict(impact=when,near=hit.round(3).tolist(),end=end.tolist(),
                outbound=[t for t,*_ in out],incoming=sorted({t for t,_ in inward}))


def solve(fs,proof):
    a,b,views=proof["first"],proof["last"],proof["views"]
    if not (0<a<b<len(fs)-1 and (fs[a]["cut"] or not fs[a-1]["live"]) and
            (fs[b+1]["cut"] or not fs[b+1]["live"]) and 12<=len(views)<=139 and
            views[0][0]==a and views[-1][0]==b and all(0<q[0]-p[0]<=2 for p,q in zip(views,views[1:]))):
        raise ValueError("invalid penalty bounds")
    if any(not f["live"] or t and f["cut"] or f.get("reset_flow") or f.get("flight3d") or
           f.get("camera_pose") or f.get("goal_region") for t,f in enumerate(fs[a:b+1])):return
    fixed=[v[0] for v in views if stationary(v)]
    if not fixed or len(fixed)<max(9,.74*(fixed[-1]-a+1)):return
    release=fixed[-1]
    if not 2<=b-release<=14:return
    sign=direction(fs,a,release)
    if not sign:return
    spot=[11 if sign<0 else 94,34]
    flight=returns(fs,views,release,b,sign)
    track={t:spot for t in range(a,release+1)}
    if flight:
        when=flight["impact"]
        for t in range(release+1,b+1):
            if t<=when:
                alpha=(t-release)/(when-release)
                u,v=spot,flight["near"]
            else:
                alpha=(t-when)/(b+1-when)
                u,v=flight["near"],flight["end"]
            track[t]=[(1-alpha)*x+alpha*y for x,y in zip(u,v)]
    else:
        if math.dist(xy(fs[release+1]["ball"]),spot)>7.35:return
    if any(math.dist(track[t],track[t+1])>7.35 for t in range(a,max(track))):return
    return dict(release=release,side=sign,held=len(fixed),flight=flight,
                path=[[*encode(pt),6] for pt in track.values()])


def apply(fs,proof,result):
    a,b=proof["first"],proof["last"]
    for t in range(a,b+1):
        f=fs[t].copy()
        f["penalty_prior"]={k:f[k] for k in ("ball","motion30","review_phase") if k in f}
        if t==a:
            f["penalty_proof"]=proof
            f["penalty_check"]={k:v for k,v in result.items() if k!="path"}
        f["review_phase"]="penalty_setup" if t<=result["release"] else "penalty_kick"
        if t-a<len(result["path"]):
            f["ball"]=result["path"][t-a]
            if "motion30" in f:f["motion30"]=[r for r in f["motion30"] if r[0]!=22]
        fs[t]=f


def recover(fs,instruments):
    stats=Counter()
    if not instruments:return stats
    for proof in proposals(fs,instruments["rows"]):
        stats["checked"]+=1
        result=solve(fs,proof)
        if not result:continue
        apply(fs,proof,result)
        stats.update(accepted=1,ticks=len(result["path"]),returns=int(bool(result["flight"])))
    return stats


def restore_and_check(frames):
    if not any("penalty_prior" in f or "penalty_proof" in f for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "penalty_proof" in f:
            if f["penalty_proof"]["first"]!=t:raise ValueError("unbound penalty proof")
            proofs.append(f["penalty_proof"])
        if "penalty_prior" in f:
            f=f.copy()
            prior=f.pop("penalty_prior")
            for k in ("ball","motion30","review_phase","penalty_proof","penalty_check"):f.pop(k,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        result=solve(replay,proof)
        if not result:raise ValueError("unconfirmed penalty")
        apply(replay,proof,result)
    if replay!=frames:raise ValueError("altered penalty")
    return base
