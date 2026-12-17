"""Reconsider isolated false ball detections even when the display has no gap.

An image classifier cannot distinguish every boot, penalty spot or tag from a
ball. Compete a sequence of observations and skips, with fixed outer anchors.
The 30 Hz samples nearest the ends of each 6 Hz interval propose paths. The
two inner samples compare the winner against the prior. Changed positions
remain estimates and cannot establish a touch.
"""
from collections import Counter,defaultdict
from math import hypot,dist
import numpy as np
from .continuous_replay import shots
from .scouting_actions import xy,SIDES,DIRECT,position
from .recovery_air import interp,occluded
from .recovery_routes import camera,encode
from .state_geometry import METRES,ORIGIN


def protected(f):
    return any(f.get(k) for k in ("goal_region","review_phase","stop","restart","net_fit","throw_fit",
                   "air_prior","flight3d","route_prior","kick_view","contact_fit","contact_motion",
                   "reset_link","reset_flow","flag_setup","stationary_proof"))


def windows(frames):
    for lo,hi in shots(frames,True):
        if hi-lo<3:continue
        pos=np.asarray([xy(f["ball"]) for f in frames[lo:hi]])
        v=np.diff(pos,axis=0)
        speed=np.linalg.norm(v,axis=1)
        acc=np.linalg.norm(np.diff(v,axis=0),axis=1)
        hot=np.flatnonzero((acc>4.7)&(np.maximum(speed[:-1],speed[1:])>4.2))+lo+1
        ranges=[]
        for t in hot.tolist():
            if protected(frames[t]) or frames[t]["ball"][2] in (1,3):continue
            a=b=t
            for sign in (-1,1):
                u=t
                for j in range(1,10):
                    k=t+sign*j
                    if k<lo or k>=hi or protected(frames[k]):break
                    u=k
                    status=frames[u]["ball"][2]
                    if status in (1,3):break
                    if status==4 and j>=3:break
                if sign>0:b=u
                else:a=u
            if (not a<t<b or frames[a]["ball"][2] not in DIRECT or frames[b]["ball"][2] not in DIRECT):continue
            if ranges and a<=ranges[-1][1] and b-ranges[-1][0]<=32:
                ranges[-1][1]=max(b,ranges[-1][1])
            elif not ranges or a>ranges[-1][1]:
                ranges.append([a,b])
        yield from ranges


def evidence(fs,rows,model,a,b,marks,raw):
    from .scouting_links import geometry
    if 5*b+2>=len(rows) or not 0<=a<b<len(fs):return
    cams={t:camera(fs[t],model) for t in range(a,b+1) if fs[t].get("camera_pose")}
    if len(cams)<.65*(b-a+1):return
    state=[]
    for t in range(a,b+1):
        active=set()
        bodies=rows[5*t+2-t%2][3]
        for hit in marks[t]:
            claim=geometry(fs[t],model,bodies,hit)
            if claim and claim["slot"] not in fs[t].get("track_dispute",()):active.add(claim["slot"])
        peaks=[]
        if raw is not None:
            peaks=[[round(float(x),3),round(float(y),3),int(q)] for x,y,_,_,q,*_ in raw[t] if q>=155]
        state.append(dict(focus=next(iter(active)) if len(active)==1 else None,radar=peaks))
    images=[]
    for j in range((b-a)*5+1):
        cam,stable=interp(cams,j+5*a)
        if cam is None or not stable:continue
        k=a*5+2+j
        points=[]
        for x,y,q in rows[k][1]:
            if q<.52 or not (25<x<935 and 40<y<513) or 384<x<576 and y>414:continue
            point=cam.ground([x,y])
            if not (-1<point[0]<106 and -1<point[1]<69):continue
            covered=bool(occluded(rows,k,x,y))
            # The penalty marks and centre spot are reliable false positives.
            spot=any(dist(point,g)<.7 for g in ((11,34),(94,34),(52.5,34)))
            points.append([*point.round(4).tolist(),round(float(q),4),int(covered),int(spot)])
        if points:images.append([j,points[:6]])
    return dict(first=a,last=b,views=images,context=state)


def setup(fs,proof):
    a,b=proof["first"],proof["last"]
    n=b-a
    if (not 0<=a<b<len(fs) or n>32 or len(proof["context"])!=n+1 or
         any(not f["live"] or protected(f) or i and f["cut"] for i,f in enumerate(fs[a:b+1]))
         or any(fs[t]["ball"][2] not in DIRECT for t in (a,b))):
        raise ValueError("unbound rebound interval")
    train=[[] for i in range(n+1)]
    checks=[]
    for j,pts in proof["views"]:
        if not 0<=j<=5*n or len(pts)>6:raise ValueError("invalid rebound samples")
        for x,y,q,body,spot in pts:
            if not (-1<x<106 and -1<y<69 and .52<=q<=1 and body in (0,1) and spot in (0,1)):
                raise ValueError("invalid ball observation")
            weight=q*(.55 if body else 1.)*(.25 if spot else 1.)
            if j%5 in (2,3):checks.append((j,[x,y],weight))
            else:
                i=(j+2)//5
                train[i].append(([x,y],weight,j-5*i))
    return train,checks


def candidates(fs,proof,train):
    a,b=proof["first"],proof["last"]
    points=[]
    for i,context in enumerate(proof["context"]):
        f=fs[a+i]
        p=f["ball"]
        cur=xy(p)
        opts=[(cur,"original")]
        spot=context["focus"]
        if spot is not None and not 0<=spot<22:raise ValueError("bad focus")
        foot=position(f,spot) if spot is not None else None
        radar=[]
        for x,y,q in context["radar"]:
            if not (0<=x<224 and 0<=y<128 and 155<=q<=255):raise ValueError("bad radar")
            if 8<x<215 and 5<y<123:radar.append((xy([x,y]),q/255))
        if i not in (0,b-a) and p[2] not in (1,3):
            extra=[(pt,"radar") for pt,q in radar]
            if foot is not None:extra.append((foot,"body"))
            extra.extend((pt,"pixel") for pt,q,delta in sorted(train[i],key=lambda v:abs(v[-1])-.7*v[1]) if q>.4)
            for pt,src in extra:
                if min(dist(pt,z) for z,_ in opts)<.52:continue
                opts.append((pt,src))
                if len(opts)>=8:break
        row=[]
        for pt,src in opts:
            image=sum(max((q*max(0.,1-dist(pt,v)/(1.25+abs(dx)*1.3)) for v,q,d in train[i] if d==dx),
                          default=0.) for dx in (-1,0,1))
            hud=max((q*max(0.,1-dist(pt,v)/3) for v,q in radar),default=0.)
            body=max(0.,1.-dist(pt,foot)/2.75) if foot is not None else 0.
            bonus=.27 if src=="original" and p[2] in DIRECT else 0.
            score=image*.8+2.25*hud+1.15*body+bonus
            if src=="body" and image<.16 and hud<.24:score-=.52
            row.append((np.array(pt),src,score))
        points.append(row)
    return points


def path(points,locked):
    """Shortest path over observed nodes, including bounded multi-tick edges."""
    n=len(points)
    bank=[{} for _ in points]
    bank[0][(0,-1,-1)]=(0.,None,None)
    for i in range(n-1):
        for j in range(i+1,min(n,i+6)):
            dt=j-i
            if dt>1 and locked[j-1]:break
            for u,(x,kind,gain) in enumerate(points[j]):
                for h,(p,_,_) in enumerate(points[i]):
                    dx,dy=(x-p)/dt
                    speed=hypot(dx,dy)
                    if speed>7.398:continue
                    log=dt*(.036*speed*speed+.12)+.26*(dt-1)**1.28-gain
                    best=None
                    for key,(old,prior,vel) in bank[i].items():
                        if key[0]!=h:continue
                        acc=0. if vel is None else hypot(dx-vel[0],dy-vel[1])
                        cost=old+log+.28*min(5.,acc)**1.6
                        if best is None or cost<best[0]:best=(cost,key,(dx,dy))
                    if best:bank[j][u,h,i]=best
    if not bank[-1]:return
    key=min(bank[-1],key=lambda k:bank[-1][k][0])
    result=[]
    t=n-1
    while t>=0:
        result.append((t,*points[t][key[0]]))
        t,key=key[2],bank[t][key][1]
    result.reverse()
    xy=np.array([p for t,p,kind,q in result])
    times=[t for t,*_ in result]
    return np.stack([np.interp(np.arange(n),times,col) for col in xy.T],axis=1),result


def support(track,checks):
    by_frame=defaultdict(list)
    for j,pos,w in checks:
        i,r=divmod(j,5)
        where=track[i]*(1-r/5)+track[i+1]*(r/5)
        error=dist(where,pos)
        by_frame[j].append((w*max(0.,1-error/2.5),float(w>=.52 and error<1.5)))
    return (round(sum(max(v[0] for v in group) for group in by_frame.values()),3),
            int(sum(max(v[1] for v in group) for group in by_frame.values())))


def corroboration(fs,a,track,context):
    focus=hud=0
    for i,row in enumerate(context):
        if row["focus"] is not None and dist(track[i],position(fs[i+a],row["focus"]))<=2.3:focus+=1
        if any(q>=185 and dist(xy([x,y]),track[i])<=2.4 for x,y,q in row["radar"]):hud+=1
    return focus,hud


def solve(fs,proof):
    a,b=proof["first"],proof["last"]
    train,checks=setup(fs,proof)
    baseline=np.array([xy(v["ball"]) for v in fs[a:b+1]])
    opts=candidates(fs,proof,train)
    locked=[v["ball"][2] in (1,3) for v in fs[a:b+1]]
    proposal=path(opts,locked)
    if not proposal:return
    track,nodes=proposal
    if np.max(np.linalg.norm(track-baseline,axis=1))<2.1:return
    v0=np.diff(baseline,axis=0)
    v1=np.diff(track,axis=0)
    variation=lambda v:float(np.sum(np.linalg.norm(np.diff(v,axis=0),axis=1)))
    if variation(v1)>variation(v0)-2.5:return
    before=support(baseline,checks)
    after=support(track,checks)
    f0,r0=corroboration(fs,a,baseline,proof["context"])
    f1,r1=corroboration(fs,a,track,proof["context"])
    if r0>r1 or f0>f1+1 or after[0]<before[0]-.25 or after[1]<before[1]-1:return
    # Compare against intervening source images. A switch of the focus label
    # alone can never justify drawing a path through an occlusion.
    strong=after[1]-before[1]>=2 and after[0]-before[0]>=.65
    mixed=(r1>r0 and f1>=f0+2 and after[0]>=before[0]-.05)
    if not (strong or mixed):return
    if any(v["ball"][2]==7 for v in fs[a:b+1]) and after[1]<.85*(b-a):return
    changed={}
    chosen={i:kind for i,p,kind,q in nodes}
    for i,pt in enumerate(track):
        if dist(baseline[i],pt)<.05:continue
        if i in (0,b-a) or locked[i]:return
        changed[a+i]=[*encode(pt),6]
    if not changed:return
    evidence=dict(before=list(before),after=list(after),focus=[f0,f1],hud=[r0,r1],
                  kinds=[chosen.get(i,"bridge") for i in range(b-a+1)])
    return changed,evidence


def apply(frames,proof,result):
    changed,report=result
    a,b=proof["first"],proof["last"]
    for t in range(a,b+1):
        f=frames[t].copy()
        if "rebound_prior" in f:raise ValueError("overlapping contested ball repairs")
        f["rebound_prior"]={k:f[k] for k in ("ball","motion30") if k in f}
        if t==a:
            f["rebound_proof"]=proof
            f["rebound_check"]=report
        if t in changed:f["ball"]=changed[t]
        if (t in changed or t+1 in changed) and "motion30" in f:
            f["motion30"]=[r for r in f["motion30"] if r[0]!=22]
        frames[t]=f


def recover(fs,rows,model,hits,raw):
    stats=Counter()
    marks=defaultdict(list)
    for h in hits:marks[h["tick"]].append(h)
    for a,b in windows(fs):
        if any("rebound_prior" in f for f in fs[a:b+1]):continue
        proof=evidence(fs,rows,model,a,b,marks,raw)
        if proof is None:continue
        stats["checked"]+=1
        result=solve(fs,proof)
        if not result:continue
        changed,report=result
        stats.update(accepted=1,ticks=len(changed),replaced=sum(fs[t]["ball"][2] in DIRECT for t in changed),
                     before=report["before"][1],after=report["after"][1])
        apply(fs,proof,result)
    return stats


def restore_and_check(frames):
    if not any("rebound_prior" in f or "rebound_proof" in f for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "rebound_proof" in f:
            if f["rebound_proof"]["first"]!=t:raise ValueError("unbound ball repair")
            proofs.append(f["rebound_proof"])
        if "rebound_prior" in f:
            f=f.copy()
            prior=f.pop("rebound_prior")
            for k in ("ball","motion30","rebound_proof","rebound_check"):f.pop(k,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        proposal=solve(replay,proof)
        if not proposal:raise ValueError("unconfirmed correction")
        apply(replay,proof,proposal)
    if replay!=frames:raise ValueError("altered ball correction")
    return base
