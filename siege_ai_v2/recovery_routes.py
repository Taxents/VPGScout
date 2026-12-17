"""Compete full ball paths inside ungrounded runs, with reversible estimates.

The first reconstruction saw one HUD reader. The second also saw the faint
HUD, field lines and focus cues. These share pixels, so no independence or
probability multiplication is assumed. Only a gap can open a search window.
All selected alternatives are reported as estimates, including a direct point
which was direct only in the other reconstruction.
"""
from collections import Counter
import math
import numpy as np
from .continuous_replay import shots
from .replay_motion import distance
from .state_geometry import Pose,ORIGIN,METRES
from .scouting_actions import DIRECT,xy


def camera(f,model):
    values=f.get("camera_pose")
    if values and values[2]>0:
        return Pose(np.asarray(values[:2]),values[2],model["lens"],model["ratio"],values[3])


def check_source(a,b):
    if (any(a.get(k)!=b.get(k) for k in ("id","vod","fps","start")) or a.get("fps")!=6
            or len(a["frames"])!=len(b["frames"]) or not a.get("persistent_slots")
            or not b.get("persistent_slots") or a.get("analysis_eligible") is not False
            or b.get("analysis_eligible") is not False):
        raise ValueError("the two paths must reconstruct one review-only broadcast")


def encode(p):
    return (np.asarray(p)/METRES+ORIGIN).round(3).tolist()


def protected(f):
    return (f["ball"][2] in DIRECT or any(f.get(k) for k in (
        "flight3d","kick_view","restart","throw_fit","contact_fit","contact_motion","aerial_touch",
        "flag_setup","goal_region","goal_context","touch_fit","pan_fit","runup_fit","net_fit")))


def windows(frames):
    """Expand to the closest direct anchors, never across a cut or a flight."""
    for lo,hi in shots(frames):
        i=lo
        while i<hi:
            if protected(frames[i]):
                i+=1
                continue
            j=i+1
            while j<hi and not protected(frames[j]) and not frames[j].get("stop") and not frames[j-1].get("stop"):
                j+=1
            if any(f["ball"][2]==7 for f in frames[i:j]):
                yield i,j
            i=j


def samples(f,rows,t,model):
    """Raw ground projections, with mini-map and permanent graphics suppressed."""
    cam=camera(f,model)
    if cam is None or t*5+2>=len(rows):return []
    point=f.get("touchline_pixel")
    raw=[]
    for p in rows[5*t+2][1]:
        a,b,q=p[:3]
        if q<.55 or not (32<a<928 and 54<b<515):continue
        edge=point and math.dist(point[:2],p[:2])<=2
        if 384<=a<=576 and b>=414 and not edge:continue
        g=cam.ground(p[:2])
        if not (-3<g[0]<108 and -4<g[1]<72):continue
        raw.append([*encode(g),round(float(q),3),int(bool(edge))])
    return raw


def neighbourhood(fs,t):
    """A competing trajectory needs temporal support on the same camera shot."""
    ticks=[t]
    for s in (-1,1):
        for k in range(1,4):
            i=t+s*k
            if i<0 or i>=len(fs) or not fs[i]["live"] or fs[max(i,i-s)]["cut"]:break
            if fs[i]["ball"][2]==7:break
            ticks.append(i)
    return ticks

def prior(prev,t):
    f=prev[t]
    if not f["live"] or f["ball"][2]==7:return
    if (f.get("flight3d") or {}).get("z",0)>.55:return
    anchors=neighbourhood(prev,t)
    if len(anchors)<3:return
    mode=f.get("camera_mode","")
    b=f["ball"]
    if f.get("goal_region"):return
    if b[2] not in DIRECT and not (
            mode in ("kickoff","goal area","goalkeeper","corner","touchline")
            or f.get("kick_view") or f.get("restart") or f.get("keeper_cue")
            or f.get("paired_ground") or f.get("throw_fit") or f.get("flag_setup")
            or f.get("stationary_proof") or f.get("reconstruction",{}).get("22")
            or any(prev[i]["ball"][2] in DIRECT for i in anchors)
            or len(anchors)>=5 and f.get("supports",{}).get("ball")):
        return
    return [*b[:3],mode,len(anchors)]


def collect(frames,prev,rows,model,a,b,setups=None):
    nodes=[]
    for t in range(a,b):
        setup=(setups or {}).get(t)
        nodes.append([prior(prev,t),samples(frames[t],rows,t,model),setup])
    return dict(first=a,last=b,nodes=nodes)


def choices(frames,proof):
    """Costs are a ranking, not calibrated detection confidences."""
    a,b=proof["first"],proof["last"]
    nodes=proof["nodes"]
    if (len(nodes)!=b-a or not 0<=a<b<=len(frames) or
            any(not f["live"] or protected(f) or i>a and f["cut"] for i,f in enumerate(frames[a:b],a))):
        raise ValueError("unbound window")
    rows=[]
    for i,(other,raw,setup) in enumerate(nodes):
        cur=frames[a+i]["ball"]
        edge=next((x for x in raw if x[3] and x[2]>=.66),None)
        def pixel_cost(p):
            if not raw:return 0.
            errors=[distance(p,q) for q in raw]
            return .95*min(4.,distance(p,edge)) if edge else .28*min(4.,min(errors))
        if cur[2]==7:
            options=[("guide",cur,5.6)]
        else:
            options=[("current",cur,pixel_cost(cur))]
        if other and not (setup and distance(other,setup)>3.5):
            x,y,status,mode,support=other
            if (not 1<=status<=6 or not 3<=support<=7 or not 6<x<216 or not 2<y<126):
                raise ValueError("invalid alternate ball evidence")
            fixed=mode in ("corner","kickoff","goal area","goalkeeper","touchline")
            cost=.16 if fixed else (.29 if status in DIRECT else 1.05)
            if cur[2]==7 or distance(cur,other)>.15:
                options.append(("primary",[x,y,6],cost+pixel_cost(other)))
        if edge and not setup:
            x,y=xy(edge)
            # Ground intersection just beyond the painted line is common under
            # zoom. Only a moving ball with nearby boots gets this constraint.
            if 0<=x<=105 and 53<=y<=71.5:
                p=encode([x,min(y,68.4)])
                options.append(("boots",[*p,6],.25+.32*(1.-edge[2])))
        if setup:
            if len(setup)!=4 or setup[2] not in ("corner","kickoff") or setup[3]<5:
                raise ValueError("unsupported stationary ball")
            options.append((setup[2],[*setup[:2],6],.1))
        rows.append(options)
    # A short missing peak inside an otherwise measured foot path is
    # bracketed in both directions. Never use an imputation as a new anchor.
    ends=[(i,p) for i,opts in enumerate(rows) for kind,p,_ in opts if kind=="boots"]
    for (l,x),(r,y) in zip(ends,ends[1:]):
        if 2<=r-l<=4 and distance(x,y)<=2.65*(r-l):
            for i in range(l+1,r):
                p=[round((u*(r-i)+v*(i-l))/(r-l),3) for u,v in zip(x[:2],y[:2])]
                rows[i].append(("bracket",[*p,6],.94))
    return rows


def constrain(result):
    """Project the flexible positions onto the speed limit with exact endpoints.

    Two camera fits can disagree by less than a metre at the join. Reject a
    change requiring a larger correction, even over multiple intervals.
    """
    fixed={"left","right","guide","current"}
    p=np.asarray([q[:2] for _,q,_ in result],float)*METRES
    if len(p)<2 or np.linalg.norm(np.diff(p,axis=0),axis=1).max()<=7.4008:return result
    initial=p.copy()
    w=[0 if src in fixed else 1 for src,_,_ in result]
    for iteration in range(24):
        complete=True
        for i in range(iteration%2,len(p)-1,2):
            step=p[i+1]-p[i]
            size=math.hypot(*step)
            if size<=7.398:continue
            if not (w[i] or w[i+1]):
                if size>7.4008:return
                continue
            shift=step*((1-7.395/size)/(w[i]+w[i+1]))
            p[i]+=w[i]*shift
            p[i+1]-=w[i+1]*shift
            complete=False
        if complete and np.linalg.norm(np.diff(p,axis=0),axis=1).max()<=7.4008:break
    if np.linalg.norm(p-initial,axis=1).max()>1.:return
    replacement=[(src,[*(point/METRES).round(3).tolist(),6] if w[i] else q,cost)
                 for i,((src,q,cost),point) in enumerate(zip(result,p))]
    if any(distance(x[1],y[1])>7.4009 for x,y in zip(replacement,replacement[1:])):return
    return replacement


def path(rows,left,right,limit=8.35):
    """Second-order dynamic programming against fixed observations on both sides."""
    def delta(p,q):
        return ((q[0]-p[0])*105/194,(q[1]-p[1])*68/106)
    if left:rows=[[("left",left,0.)]]+rows
    if right:rows=rows+[[("right",right,0.)]]
    active={(-1,i):(r[2],None) for i,r in enumerate(rows[0])}
    back=[]
    for step in range(1,len(rows)):
        previous,current=rows[step-1],rows[step]
        links={}
        layer={}
        for (h,i),(cost,velocity) in active.items():
            src,p,_=previous[i]
            for j,(dst,q,value) in enumerate(current):
                shift=delta(p,q)
                speed=math.hypot(*shift)
                if speed>limit:continue
                accel=math.dist(shift,velocity) if velocity else 0
                # A pass, tackle or deflection can change velocity at once.
                loss=(cost+value+.036*speed*speed+.19*min(accel,3.8)**1.5+3*max(0,speed-7.4)**2
                      +.36*(src!=dst and src!="left" and dst!="right"))
                if (i,j) not in layer or layer[i,j][0]>loss:
                    links[i,j]=h
                    layer[i,j]=(loss,shift)
        if not layer:return
        back.append(links)
        active=layer
    i,j=min(active,key=lambda k:active[k][0])
    order=[j]
    for layer in reversed(back):
        order.append(i)
        i,j=layer[i,j],i
    result=constrain([row[k] for row,k in zip(rows,reversed(order))])
    if result is None:
        if limit<=7.401:return
        return path(rows[int(bool(left)):len(rows)-int(bool(right))],left,right,7.4008)
    return result[int(bool(left)):len(result)-int(bool(right))]


def solve(frames,proof):
    a,b=proof["first"],proof["last"]
    candidates=choices(frames,proof)
    if not any(len(r)>1 for r in candidates):return
    left=frames[a-1]["ball"] if a and frames[a-1]["live"] and not frames[a]["cut"] else None
    right=frames[b]["ball"] if b<len(frames) and frames[b]["live"] and not frames[b]["cut"] else None
    solution=path(candidates,left,right)
    if not solution:return
    changed=[(a+i,src,q) for i,(src,q,_) in enumerate(solution) if src not in ("guide","current")]
    if not any(frames[t]["ball"][2]==7 for t,_,_ in changed):return
    # Never promote isolated specular peaks. A carry has at least three
    # distinct image samples. Surrounding anchors constrain the end points.
    if 0<sum(source=="boots" for t,source,p in changed)<3:
        rows=[[option for option in row if option[0] not in ("boots","bracket")] for row in candidates]
        solution=path(rows,left,right)
        if not solution:return
        changed=[(a+i,src,q) for i,(src,q,_) in enumerate(solution) if src not in ("guide","current")]
    return changed if any(frames[t]["ball"][2]==7 for t,_,_ in changed) else None

def apply(fs,proof,result):
    from .state_reset_links import solve as links
    a=proof["first"]
    changed={t:(label,p) for t,label,p in result}
    affected={a}
    for t in changed:
        affected.add(t)
        if t and fs[t-1]["live"] and not fs[t]["cut"] and any(k==22 for k,_ in fs[t-1].get("motion30",())):
            affected.add(t-1)
        if t+1<len(fs) and fs[t+1].get("reset_flow"):affected.add(t+1)
    for t in sorted(affected):
        old=fs[t]
        f=old.copy()
        if "route_prior" not in f:
            f["route_prior"]={k:f[k] for k in ("ball","motion30","reset_link","reset_flow") if k in f}
        if t==a:f["route_proof"]=proof
        if t in changed:
            label,p=changed[t]
            f.update(ball=p,ball_route=label)
        if "motion30" in f and (t in changed or t+1 in changed and not fs[t+1]["cut"]):
            f["motion30"]=[r for r in f["motion30"] if r[0]!=22]
        fs[t]=f
    for t in sorted(affected):
        f=fs[t]
        if f.get("reset_flow"):
            link=links(fs,t,f["reset_flow"])
            if link:
                f["reset_link"]=link
            else:
                del f["reset_link"],f["reset_flow"]


def recover(current,original,rows,setups=None):
    check_source(current,original)
    frames=current["frames"]
    prev=original["frames"]
    stats=Counter()
    for a,b in list(windows(frames)):
        proof=collect(frames,prev,rows,current["projection_model"],a,b,setups)
        solution=solve(frames,proof)
        if not solution:continue
        stats["runs"]+=1
        for t,kind,p in solution:
            stats[kind]+=1
            stats["gained" if frames[t]["ball"][2]==7 else "adjusted"]+=1
        apply(frames,proof,solution)
    return stats


def restore_and_check(frames):
    if not any("route_prior" in f or "route_proof" in f or "ball_route" in f for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "route_proof" in f:
            if f["route_proof"]["first"]!=t:raise ValueError("unbound ball path")
            proofs.append(f["route_proof"])
        if "route_prior" in f:
            f=f.copy()
            prior=f.pop("route_prior")
            for k in ("ball","motion30","reset_link","reset_flow","ball_route","route_proof"):f.pop(k,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        solution=solve(replay,proof)
        if not solution:raise ValueError("invalid ball path evidence")
        apply(replay,proof,solution)
    if replay!=frames:raise ValueError("recovered ball path was altered")
    return base
