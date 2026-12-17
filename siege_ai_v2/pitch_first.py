"""Camera-first 11v11 replay. All coordinates are in the common HUD plane.
No live database dependencies. No derived locations are contact evidence.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .anonymous_projection import calibrate, rectify
from .replay_motion import distance, between

RADAR, ESTIMATE, PEER, CAMERA = 1,2,3,4
METRES=np.array([105/194,68/106])


@dataclass
class Scene:
    # Each player sensor row contains two groups of [x,y,optional symbol or fragment].
    radar:list
    feet:list
    camera_ball:list
    radar_ball:list
    live:list
    cuts:set
    model:dict
    symbols:tuple=()
    peer:dict=None
    stops:set=None
    flight:set=None
    contacts:set=None
    lines:dict=None
    pixels:dict=None
    ball_peaks:dict=None
    pitch_cues:dict=None
    turf:dict=None
    disputed_shirts:set=None
    ball_registration:object=None
    additional_poses:dict=None
    field_evidence:dict=None
    touchline_pixels:dict=None


def inside(p):
    return 12<=p[0]<=211 and 8<=p[1]<=119


def register(scene):
    """Fit pan/zoom from either team and score against both, without using the ball."""
    m=scene.model
    lens,ratio=m["lens"],m["ratio"]
    fits={}
    for t,(feet,radar) in enumerate(zip(scene.feet,scene.radar,strict=True)):
        if not scene.live[t]:
            continue
        bodies=[np.asarray([p[:2] for p in side],float).reshape(-1,2) for side in feet]
        dots=[]
        for side,points in enumerate(radar):
            combined=[p[:2] for p in points]
            for p in (scene.peer or {}).get((t,side),()):
                if len(combined)<11 and all(distance(p,q)>2.4 for q in combined):
                    combined.append(p[:2])
            dots.append(np.asarray(combined,float).reshape(-1,2))
        projected=[rectify(g,lens,ratio) for g in bodies]
        candidates=[]
        seeds=list(zip(bodies,dots))
        if not any(min(len(a),len(b))>=5 for a,b in seeds):
            # Sparse sides can jointly determine pan and scale. The refinement
            # below still requires five team-consistent one-to-one matches.
            seeds.append((np.vstack(bodies),np.vstack(dots)))
        for a,b in seeds:
            fit=calibrate(a,b,lens,ratio,m["scale"])
            if not fit:
                continue
            scale,origin=fit["scale"],np.array(fit["origin"])
            # Refine only with unique, same-team inliers.
            for radius in (2.,1.55):
                pairs=[]
                for x,y in zip(projected,dots):
                    cost=cdist((x*scale+origin)*METRES,y*METRES)
                    i,j=linear_sum_assignment(np.where(cost<=radius,cost,999))
                    pairs.extend((x[u],y[v]) for u,v in zip(i,j) if cost[u,v]<=radius)
                if len(pairs)<5:
                    break
                x,y=map(np.asarray,zip(*pairs))
                a0=x-x.mean(0)
                den=(a0*a0).sum()
                if den<=1:
                    break
                scale=float((a0*(y-y.mean(0))).sum()/den)
                origin=(y-x*scale).mean(0)
            else:
                errors=np.linalg.norm((x*scale+origin-y)*METRES,axis=1)
                if .77*m["scale"]<scale<1.23*m["scale"] and np.median(errors)<.95:
                    candidates.append((len(y),float(errors.mean()),scale,origin))
        if candidates:
            candidates.sort(key=lambda c:(-c[0],c[1]))
            n,e,s,o=candidates[0]
            if any(k>=n-1 and distance(v,o)>2.4 for k,_,_,v in candidates[1:]):
                continue
            fits[t]=(s,o,n,e)
    if scene.field_evidence:
        from .recovery_geometry import select,verify
        candidates,scene.turf=select(scene.field_evidence,scene.model,scene.live,scene.cuts)
        scene.lines=verify(candidates,scene.turf,fits)
    for t,(s,o,kind,score) in (scene.lines or {}).items():
        if t not in fits and scene.live[t]:
            fits[t]=(s,o,-1,1-score)
    # Interpolate camera parameters only inside a single shot. Body points
    # still have to exist on the camera at the target timestamp.
    for a,b in zip(sorted(fits),sorted(fits)[1:]):
        if not 1<b-a<=7 or any(t in scene.cuts or not scene.live[t] for t in range(a+1,b+1)):
            continue
        s,x,*_=fits[a]
        r,y,*_=fits[b]
        if abs(s-r)>.008 or distance(x,y)>3.5*(b-a):
            continue
        for t in range(a+1,b):
            u=(t-a)/(b-a)
            fits[t]=(s+(r-s)*u,x+(y-x)*u,0,None)
    # Track camera translation from the common motion of independent feet.
    # Require support from both sides and agreement from both time directions.
    recovered={}
    edges={}
    for step in (1,-1):
        for start in sorted(fits):
            scale,origin,n,_=fits[start]
            if not n or start+step in fits:
                continue
            for hop in range(1,13):
                t=start+step*hop
                if (not 0<=t<len(scene.live) or t in fits or not scene.live[t]
                        or max(t,t-step) in scene.cuts):
                    break
                shifts=[]
                for side in (0,1):
                    def coords(i):
                        xy=np.array([p[:2] for p in scene.feet[i][side]],float).reshape(-1,2)
                        return rectify(xy,lens,ratio)*scale
                    a,b=coords(t-step),coords(t)
                    pairs=match(a.tolist(),b.tolist(),4.)
                    if len(pairs)<2:
                        break
                    shifts.extend(a[i]-b[j] for i,j in pairs)
                else:
                    delta=np.median(shifts,axis=0)
                    if np.sum(np.linalg.norm((shifts-delta)*METRES,axis=1)<1.25)<6:
                        break
                    origin=origin+delta
                    spread=np.linalg.norm((shifts-delta)*METRES,axis=1)
                    if (hop<=3 or hop<=7 and len(shifts)>=9 and np.median(spread)<.75) and np.linalg.norm(delta*METRES)<2.5:
                        edges.setdefault(t,[]).append((scale,origin,0,None))
                    if step==1:
                        recovered[t]=(origin,scale,hop)
                    elif t in recovered:
                        x,s,h=recovered[t]
                        if distance(origin,x)<1.8 and abs(s-scale)<.004:
                            # Defer insertion until both propagation passes finish.
                            recovered[t]=(x+(origin-x)*h/(h+hop),s+(scale-s)*h/(h+hop),0)
                    continue
                break
    for t,(x,s,h) in recovered.items():
        if h==0:
            fits[t]=(s,x,0,None)
    for t,choices in edges.items():
        if t not in fits and len(choices)==1:
            fits[t]=choices[0]
    from .turf_motion import extend
    extend(scene,fits)
    return fits


def camera(scene,fits,include_air=False,ball_only=False):
    """Use actual foot/ball detections. No proxy point for an invisible body."""
    output=[[[],[]] for _ in scene.live]
    balls=[None]*len(output)
    for t,(scale,origin,n,_) in fits.items():
        def project(p):
            x,y=rectify(np.array([p[:2]],float),scene.model["lens"],scene.model["ratio"])[0]*scale+origin
            return [round(float(x),3),round(float(y),3)]
        for side in (() if ball_only else (0,1)):
            points=[]
            for j,body in enumerate(scene.feet[t][side]):
                p=project(body)
                if inside(p):
                    points.append([*p,body[2],j])
            output[t][side]=points
        ball=scene.camera_ball[t]
        threshold=.45 if t in (scene.contacts or ()) else .65
        if ball and ball[2]>=threshold and (include_air or t not in (scene.flight or ())) and inside(p:=project(ball)):
            # Propagated geometry often puts the detector on a penalty spot.
            # Only admit strong goalmouth detections near a fresh calibration.
            # ball_path still requires temporal support and filters flight.
            if n==-2 and (ball[2]<.90 or fits[t][3]>.25 or
                          min(distance(p,goal) for goal in ((14,64),(208,64)))>4.5):
                continue
            balls[t]=p
    return output,balls


def match(a,b,limit):
    if not a or not b:
        return []
    cost=cdist(np.array([p[:2] for p in a])*METRES,np.array([p[:2] for p in b])*METRES)
    i,j=linear_sum_assignment(np.where(cost<=limit,cost,999))
    return [(int(u),int(v)) for u,v in zip(i,j) if cost[u,v]<=limit]


def fuse(scene,projected,t,side):
    """Camera wins a matched location. A radar marker can identify that body.
    Unmatched camera extras require temporal support and an available place.
    """
    cam=projected[t][side]
    hud=scene.radar[t][side]
    fixed=bool(scene.symbols) and side==0
    pairs={v:u for u,v in match(cam,hud,2.1)}
    used=set(pairs.values())
    result=[]
    for v,(x,y,k) in enumerate(hud):
        if v in pairs:
            p=cam[pairs[v]]
            # A contradictory overhead marker must not transfer a roster slot.
            persistent=any(0<=u<len(projected) and scene.live[u] and max(t,u) not in scene.cuts
                           and any(distance(p,q)<2.35 for q in projected[u][side])
                           for u in (t-1,t+1))
            if (persistent or distance(p,(x,y))<.95) and (not fixed or p[2] is None or p[2]==k):
                result.append([*p[:2],k,CAMERA,p[3]])
                continue
        result.append([x,y,k,RADAR,v])
    extras=[]
    for j,p in enumerate(cam):
        if j in used or any(distance(p,q)<1.9 for q in result):
            continue
        # A player overlapping an official can still have a real radar dot.
        # Only veto creating a separate, otherwise unmarked player.
        if scene.disputed_shirts and (t,side,p[3]) in scene.disputed_shirts:continue
        support=sum(any(distance(p,r)<=2.1 for r in projected[u][side])
                    for u in (t-1,t+1) if 0<=u<len(projected) and max(u,t) not in scene.cuts)
        if support==0:
            continue
        key=p[2] if fixed else None
        if key is not None and any(r[2]==key for r in result):
            continue
        extras.append((support,[*p[:2],key,CAMERA,p[3]]))
    for _,p in sorted(extras,key=lambda z:(z[1][2] is not None,z[0]),reverse=True):
        if len(result)>=11:
            break
        if not any(distance(p,q)<1.75 or p[2] is not None and q[2]==p[2] for q in result):
            result.append(p)
    for j,p in enumerate((scene.peer or {}).get((t,side),())):
        if len(result)<11 and all(distance(p,q)>2.4 for q in result):
            result.append([*p[:2],None,PEER,j])
    return result


def association(observations,live,cuts,fixed,reverse=False):
    """Assign the whole side at once. Private dormant slots allow missed detections."""
    n=len(live)
    labels=list(fixed) if fixed else list(range(11))
    history=[[] for _ in labels]
    out=[{} for _ in live]
    for t in (range(n-1,-1,-1) if reverse else range(n)):
        if not live[t] or t+int(reverse) in cuts:
            history=[[] for _ in labels]
        if not live[t]:
            continue
        rows=observations[t]
        if not rows:
            continue
        if len(rows)>11:
            raise ValueError("Too many simultaneous markers")
        cost=np.full((len(rows),11),1e5)
        for k,path in enumerate(history):
            recent=path and abs(t-path[-1][0])<=19
            if recent:
                u,prev=path[-1]
                dt=abs(t-u)
                predicted=prev[:2]
                if len(path)>1 and abs(u-path[-2][0])<=2:
                    v,q=path[-2]
                    predicted=between(prev[:2],q[:2],-min(3,dt)/abs(u-v))
            for j,p in enumerate(rows):
                if fixed and p[2] is not None:
                    if labels[k]==p[2]:
                        cost[j,k]=-1000.
                    continue
                if not recent:
                    cost[j,k]=5.+.01*k
                    continue
                d=distance(prev,p)
                same=not fixed and prev[2] is not None and prev[2]==p[2]
                if d<=1.1+2.05*dt:
                    cost[j,k]=.55*distance(predicted,p)+.45*d+.14*dt-4*same
                else:
                    # Preserve the visible body even when its old slot cannot
                    # explain it. Resolve starts a new anonymous segment.
                    cost[j,k]=20+max(0,20-dt)+d*.01
        # Unlabelled camera sightings must not evict an observed symbol.
        row,col=linear_sum_assignment(cost)
        for j,k in zip(row,col):
            if cost[j,k]>=1e4:
                continue
            p=rows[j]
            history[k].append((t,p))
            history[k]=history[k][-2:]
            out[t][int(k)]=int(j)
    return out


def resolve(obs,live,cuts,fixed,max_gap):
    """Agreement of forward/backward paths determines which gaps may be bridged."""
    forward=association(obs,live,cuts,fixed)
    backward=association(obs,live,cuts,fixed,True)
    back=[{j:k for k,j in f.items()} for f in backward]
    result=[[] for _ in live]
    last={}
    segments=Counter()
    for t,assigned in enumerate(forward):
        if t in cuts or not live[t]:
            last.clear()
        for k,j in assigned.items():
            p=obs[t][j]
            # A position is not a name. Unmarked bodies have anonymous keys,
            # even if the spatial assignment uses a free roster slot.
            label=(fixed[k] if p[2] is not None else -1-k) if fixed else k
            ok=False
            if k in last:
                a,i=last[k]
                q=obs[a][i]
                dt=t-a
                supported=(fixed and p[2]==q[2]==label) or (not fixed and p[2] is not None and p[2]==q[2])
                consensus=back[t].get(j) is not None and back[t][j]==back[a].get(i)
                ok=(supported or consensus) and dt<=max_gap+1 and distance(p,q)<=1.1+dt*2.05
                if ok and dt>1:
                    # Reject long anonymous exchanges and paths through occupied locations.
                    if not supported and dt>7:
                        ok=False
                    pts=[between(q[:2],p[:2],(u-a)/dt) for u in range(a+1,t)]
                    if any(any(distance(x,r[:2])<1.25 for r in obs[u]) or
                           any(distance(x,r[1:3])<1.25 for r in result[u])
                           for u,x in enumerate(pts,a+1)):
                        ok=False
                    if ok:
                        for u,x in enumerate(pts,a+1):
                            tag=(-1-k if fixed and not supported else label)
                            result[u].append([tag,*x,ESTIMATE,segments[k],a,t])
            if not ok:
                segments[k]+=1
            result[t].append([label,*p[:2],p[3],segments[k],p[4]])
            last[k]=(t,j)
    return result


def field_markings(scene,cam):
    """A painted spot follows the camera pan in pixels but stays fixed on grass."""
    suspect=set()
    for spot in ((34.32,64),(187.68,64)):
        run=[]
        for t in range(len(cam)+1):
            if run and (t==len(cam) or t in scene.cuts or not scene.live[t]
                        or t-run[-1]>3 or (cam[t] and distance(cam[t],spot)>4.4)):
                if len(run)>=5 and not any(scene.radar_ball[i] and
                        distance(scene.radar_ball[i],spot)<3 for i in run):
                    suspect.update(run)
                run=[]
            if t<len(cam) and scene.live[t] and cam[t] and distance(cam[t],spot)<=4.4:
                run.append(t)
    return suspect


def temporal_candidates(scene,fits,cam,anchors):
    """Keep competing temporal peaks until the whole ball trajectory is scored."""
    from .recovery_touchline import allow
    rows={}
    for t,peaks in (scene.ball_peaks or {}).items():
        if t not in fits or fits[t][2]==-2 or not peaks or t in (scene.flight or ()):continue
        scale,origin,*_=fits[t]
        xy=rectify(np.array([p[:2] for p in peaks],float),
                   scene.model["lens"],scene.model["ratio"])*scale+origin
        for (x,y,q),loc in zip(peaks,xy):
            if q<.60 or not inside(loc):continue
            if 388<=x<=572 and 416<=y<=526 and not allow(scene,t,(x,y)):continue
            p=loc.round(3).tolist()
            if any(distance(p,spot)<3.5 for spot in ((34.32,64),(187.68,64),(111,64))):continue
            if scene.radar_ball[t] and distance(p,scene.radar_ball[t])>2.5:continue
            rows.setdefault(t,[]).append((p,q))
    result={}
    for t,row in rows.items():
        for p,q in row:
            support=0
            for u in (t-1,t+1):
                if max(t,u) in scene.cuts or not 0<=u<len(cam) or not scene.live[u]:continue
                nearby=[r for r,_ in rows.get(u,[])]+[cam[u],scene.radar_ball[u]]
                support+=any(r and distance(p,r)<5.5 for r in nearby)
            if not support:continue
            # A row of white boots is also temporally coherent. Require the
            # proposed track to agree with nearby independent evidence.
            backed=0
            for step in (1,-1):
                for d in range(1,5):
                    u=t+d*step
                    if not 0<=u<len(cam) or max(u,u-step) in scene.cuts or not scene.live[u]:break
                    r=anchors[u]
                    if r and r[2]!=ESTIMATE:
                        if distance(p,r)<=1.4+2.6*d:backed+=1
                        break
            if backed==2 and (support==2 or q>=.85):
                result.setdefault(t,[]).append((p,.75*q+.25*support))
    return result


def depth_mask(scene,fits):
    from .ball_depth import airborne
    _,raw=camera(scene,fits,include_air=True,ball_only=True)
    return airborne(scene,raw)


def ball_path(scene,cam,max_gap=6,alternate=None,fits=None):
    """Viterbi decode camera, radar and unknown jointly in each shot.
    A ball high above the pitch cannot use a ground-plane camera transform.
    """
    from .recovery_touchline import allow
    out=[None]*len(scene.live)
    air=depth_mask(scene,fits) if fits else {}
    if air:
        cam=[None if t in air else p for t,p in enumerate(cam)]
    markings=field_markings(scene,cam)
    peaks={}
    if fits and scene.ball_peaks:
        anchors=ball_path(scene,cam,max_gap,alternate)
        clean=[None if t in markings else p for t,p in enumerate(cam)]
        peaks=temporal_candidates(scene,fits,clean,anchors)
    starts=sorted({0,len(out)}|set(scene.cuts)|{i for i,v in enumerate(scene.live) if not v})
    for lo,hi in zip(starts,starts[1:]):
        if not scene.live[lo]:
            lo+=1
        if lo>=hi:
            continue
        # A missing detection cannot erase the last known ball location.
        # At 6 Hz, 18 ticks suffice to traverse the whole pitch at the gate.
        # Keep the best older prefix, never restart through a one-frame gap.
        records=[]
        best=(0.,None)
        prefix=[]
        for t in range(lo,hi):
            p=cam[t]
            hud=scene.radar_ball[t]
            choices=[]
            if p and t not in markings:
                # The camera may see the floating ball, the radar itself, or a
                # repeated overlay. Ground-level agreement or contact takes priority.
                x,y,q=scene.camera_ball[t]
                contact=t in (scene.contacts or ())
                agree=hud is not None and distance(p,hud)<=2.5
                near=sum(1 for j in (t-1,t+1) if lo<=j<hi and cam[j] and distance(p,cam[j])<7.4)
                occluded=(396<=x<=564 and 424<=y<=522 and not allow(scene,t,(x,y))) or x<18 or x>942
                if agree or contact or (near and not occluded):
                    score=3.4 if agree else 2.8 if contact else 1.1+q
                    if hud and not agree and not contact:
                        score-=2.2
                    choices.append(([*p,CAMERA],score))
            if hud:
                choices.append(([*hud[:2],RADAR],2.1))
            for loc,score in (() if t in air else peaks.get(t,())):
                if all(distance(loc,r)>.75 for r,_ in choices):
                    choices.append(([*loc,CAMERA],score))
            if alternate and t in alternate and t not in air:
                loc,quality=alternate[t]
                choices.append(([*loc[:2],PEER],quality))
            setup=(getattr(scene,"stationary_kicks",None) or {}).get(t)
            if setup:
                # The set-piece aiming line crosses the radar at midfield.
                # Retain only physically plausible observations near the flag.
                choices=[(position,weight) for position,weight in choices if distance(position,setup)<4.]
            current=[]
            for point,score in choices:
                value,parent=0.,None
                if len(prefix)>=19:
                    old,node=prefix[-19]
                    if old>6:
                        value,parent=old-6,node
                for dt,row in enumerate(reversed(records[-18:]),1):
                    for node in row:
                        total,u,q,_=node
                        jump=distance(point,q)
                        if jump>7.4*dt:
                            continue
                        switch=.65 if (point[2]==PEER)!=(q[2]==PEER) else 0
                        turn=0
                        if node[3] and dt==1 and u-node[3][1]==1:
                            prev=node[3][2]
                            turn=.22*distance(point,(2*q[0]-prev[0],2*q[1]-prev[1]))
                        candidate=total-.13*jump-(1.6 if dt>1 else 0)-switch-turn
                        if candidate>value:
                            value,parent=candidate,node
                node=(value+score+1.7,t,point,parent)
                current.append(node)
                if node[0]>best[0]:
                    best=node[0],node
            records.append(current)
            prefix.append(best)
        node=best[1]
        while node is not None:
            _,t,out_point,node=node
            out[t]=out_point
        last=None
        for t in range(lo,hi):
            if t in (scene.stops or ()) or t-1 in (scene.stops or ()):
                last=None
            if not out[t]:
                continue
            if last is not None and 1<t-last<=max_gap+1 and distance(out[last],out[t])<=7.4*(t-last):
                for u in range(last+1,t):
                    out[u]=[*between(out[last][:2],out[t][:2],(u-last)/(t-last)),ESTIMATE]
            last=t
    return out


def solve(scene,max_gap=18):
    fits=register(scene)
    # A corner reticle is a ground-level camera. Field-flow extrapolation
    # can survive the dissolve but its wide lens cannot describe that view.
    # Keep every radar observation and let the measured flag locate the ball.
    close=getattr(scene,"stationary_kicks",None) or {}
    for t in close:fits.pop(t,None)
    projected,cam_ball=camera(scene,fits)
    if scene.ball_registration is not None:
        from .scouting_pose import recover
        scene.additional_poses=recover(scene,scene.ball_registration,fits)
        for t in close:scene.additional_poses.pop(t,None)
        fits.update(scene.additional_poses)
        _,cam_ball=camera(scene,fits,ball_only=True)
    groups=[]
    for side in (0,1):
        observations=[fuse(scene,projected,t,side) if live else [] for t,live in enumerate(scene.live)]
        groups.append(resolve(observations,scene.live,scene.cuts,scene.symbols if not side else (),max_gap))
    ball=ball_path(scene,cam_ball,fits=fits)
    return groups,ball,fits,projected,cam_ball
