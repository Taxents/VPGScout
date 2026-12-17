"""Recognise restarts from geometry and the movement following the setup.

The clock, the feet and the markings answer different questions. A score
change cannot localise a ball, and a centered halfway line can be ordinary
play. Use the actual camera observations for the setup, then require a
compatible departure. Never infer a named taker, assist or shot location.
"""
from collections import Counter
import math
import numpy as np
from .continuous_replay import shots
from .scouting_actions import DIRECT, SIDES, xy
from .recovery_penalty import stationary
from .recovery_phases import clusters
from .recovery_routes import camera, encode
from .state_geometry import Pose

CENTRE=(52.5,34.)
MAX_STEP=7.34


def consecutive(fs,a,b):
    return 0<=a<=b<len(fs) and all(f["live"] and (t==a or not f.get("cut"))
                                      for t,f in enumerate(fs[a:b+1],a))


def clear(fs,a,b):
    return consecutive(fs,a,b) and not any(
        any(f.get(k) for k in ("contact_motion","flight3d","throw_fit","net_fit","goal_region",
                                "penalty_prior","challenge_prior","placement_prior","reset_flow"))
        for f in fs[a:b+1])


def supported_exit(fs,t,place):
    """Two distinct measurements moving away from a known set piece."""
    if not consecutive(fs,t,t+1):return False
    a,b=(f["ball"] for f in fs[t:t+2])
    if a[2] not in DIRECT or b[2] not in DIRECT:return False
    x=np.asarray(xy(a))-place
    y=np.asarray(xy(b))-place
    return (.65<=math.hypot(*x)<=5.4 and 1.65<=math.hypot(*y)<=10.
            and 1.05<=math.dist(x,y)<5.5 and x@(y-x)>.12)


def midfields(fs,rows,model,field):
    # Reproject the actual detected body with the independent line fit,
    # including when the slot solver assigned it to a different participant.
    confirmed={}
    for t,(scale,o,kind,quality) in (field or {}).get("lines",{}).items():
        if not (kind=="circle" and quality>=.83 and 0<=t<len(fs) and fs[t]["live"]):continue
        x,y=xy(o)
        if abs(x-52.5)>.48 or abs(y-38.5)>1.9:continue
        cam=Pose(np.array((x,y)),scale,model["lens"],model["ratio"],.8)
        feet=[]
        for u,v,h,q,*_ in rows[5*t+2-t%2][3]:
            if q<.55 or not 15<h<66:continue
            p=cam.ground([u,v])
            if math.dist(p,CENTRE)<1.6:feet.append(p)
        spot=min(feet,key=lambda x:math.dist(x,CENTRE)).round(3).tolist() if feet else None
        confirmed[t]=[t,round(x,4),round(y,4),round(quality,4),spot]
    for group in clusters(confirmed,3):
        a,b=group[0],group[-1]
        if len(group)<7 or b-a>100 or not consecutive(fs,a,b):continue
        yield dict(kind="kickoff",first=a,last=b,views=[confirmed[t] for t in group])


def kickoff(fs,proof):
    a,b=proof["first"],proof["last"]
    obs=proof["views"]
    if not (7<=len(obs)<=b-a+1<=101 and obs[0][0]==a and obs[-1][0]==b and
            all(0<j[0]-i[0]<=3 for i,j in zip(obs,obs[1:])) and
            all(abs(x-52.5)<=.481 and abs(y-38.5)<=1.901 and .83<=q<=1. for _,x,y,q,_ in obs)):
        raise ValueError("unbound kickoff geometry")
    stance=[p for *_,p in obs if p]
    if (len(stance)<max(5,.68*(b-a+1)) or any(math.dist(p,CENTRE)>1.601 for p in stance)
            or max(np.std(stance,axis=0))>.50):return
    # In some broadcasts the camera briefly swings towards the kickoff
    # graphic before returning to the stationary taker.
    departures=[t for t in range(max(a+4,b-6),min(len(fs)-1,b+16))
                if supported_exit(fs,t,CENTRE) and consecutive(fs,a,t+1)]
    if not departures:return
    t=departures[0]
    if t>b+5:
        holder=0
        for f in fs[b+1:t]:
            if any(p[3] in DIRECT and math.dist(xy(p[1:]),CENTRE)<1.8
                   for side in SIDES for p in f[side]):holder+=1
        if holder<(t-b-1)*.5:return
    if sum(f["ball"][2]==7 or math.dist(xy(f["ball"]),CENTRE)>2.1 for f in fs[a:t])<3:return
    # Avoid moving the first pass back to the spot. A direct ball close to
    # the spot may already be travelling, so retain that measured prefix.
    while t>a+4 and fs[t-1]["ball"][2] in DIRECT and math.dist(xy(fs[t-1]["ball"]),CENTRE)<1.2:
        t-=1
    return place(fs,a,t-1,CENTRE,"kickoff",len(stance))


def frontal(fs,instruments,changes):
    """Find a whole penalty shot, bridging missed posts during lens zoom."""
    if not instruments:return
    views={r["t"]:[r["t"],*r["goal"]] for r in instruments["rows"] if "goal" in r and r["goal"]}
    events=[round(float(c["timestamp_s"])*6) for c in changes if c.get("score")]
    for a,h in shots(fs,True):
        if not 19<=h-a<=125 or h+4>=len(fs) or not fs[h].get("cut"):continue
        group=[views[t] for t in range(a,h) if t in views]
        if len(group)<16:continue
        event=next((k for k in events if h-4<=k<h+58),None)
        if event is None:continue
        yield dict(kind="penalty",first=a,last=h-1,views=group,score_read=event)


def scored(fs,proof):
    a,b=proof["first"],proof["last"]
    views=proof["views"]
    if not (19<=b-a+1<=125 and 16<=len(views)<=b-a+1 and a<=views[0][0]<=a+3
            and b-13<=views[-1][0]<=b and b-3<=proof["score_read"]<=b+58
            and all(0<y[0]-x[0]<=10 for x,y in zip(views,views[1:]))):return
    if (b+4>=len(fs) or not fs[b+1]["cut"] or not (fs[a]["cut"] or a==0 or not fs[a-1]["live"])
            or not clear(fs,a,b) or any(f.get("camera_pose") for f in fs[a:b+1])):return
    returning=[f["camera_pose"] for f in fs[b+1:b+21] if f["live"] and f.get("camera_pose")]
    if sum(abs(v[0]-52.5)<1 and abs(v[1]-38.5)<2 for v in returning)<5:return
    held=[v for v in views if stationary(v)]
    if len(held)<max(14,.56*len(fs[a:b+1])):return
    release=held[-1][0]
    if not 4<=b-release<=11 or held[-1][2]-held[-1][1]<(held[0][2]-held[0][1])*1.15:return
    # The stationary shot can fool the HUD ball head. Require BOTH a keeper
    # at this goal and one distinct player approaching this penalty mark.
    signs=[]
    for sign,x in ((-1,11.),(1,94.)):
        spot=(x,34.)
        keeper=0
        runners=Counter()
        for t in range(release-5,min(b,release+3)+1):
            f=fs[t]
            for j,k in enumerate(SIDES):
                for i,p in enumerate(f[k]):
                    if p[3] not in DIRECT:continue
                    point=xy(p[1:])
                    if math.dist(point,(x+11*sign,34))<2.8:keeper+=1
                    if math.dist(point,spot)<2.5:runners[11*j+i]+=1
        if keeper>=4 and len(runners)==1 and max(runners.values())>=4:
            signs.append((sign,spot))
    if len(signs)!=1:return
    sign,spot=signs[0]
    # The scored goal and the next kick establish the destination region,
    # not a side-net location or a measured trajectory in the goal mouth.
    path={t:[*encode(spot),6] for t in range(a,release+1)}
    phases={t:"penalty_setup" for t in path}
    for t in range(release+1,b+1):
        frac=min(1.,(t-release)/3.)
        path[t]=[*encode((spot[0]+11*sign*frac,34)),6 if frac<1 else 7]
        phases[t]="penalty_kick" if t<=release+3 else "post_goal"
    return dict(path=path,phases=phases,summary=dict(kind="penalty",start=a,held=release,
                support=len(held),end=b+1,location=list(spot),resolution="goal region"))


def place(fs,a,b,point,kind,n,tail=None):
    """Bridge the lead-in as explicitly unobserved, never as a pass.

    A camera dissolve or a dead ball may sit between a legitimate shot and
    the new setup. Keep the shot and every active sample. If a valid join
    cannot be made without moving live observations, abstain.
    """
    if b-a<3 or not clear(fs,a,b):return
    if any(f.get("stop") for f in fs[a:b+1]):return
    path={t:[*encode(point),6] for t in range(a,b+1)}
    phases={t:kind for t in path}
    for t,p in (tail or {}).items():
        path[t]=[*encode(p),6]
    c=max(path)
    if not clear(fs,a,c):return
    if c+1<len(fs) and fs[c+1]["live"] and not fs[c+1]["cut"]:
        if math.dist(xy(path[c]),xy(fs[c+1]["ball"]))>MAX_STEP:return
    # First try joining at the observed first frame. If it is separated
    # from the previous event, leave unobserved guide positions in the fade.
    i=a
    while kind!="throw_in" and i>0 and fs[i-1]["live"] and not fs[i]["cut"]:
        left=fs[i-1]
        if math.dist(xy(left["ball"]),point)<=MAX_STEP*(a-i+1):break
        if (a-i>=12 or left.get("stop") or not clear(fs,i-1,i) or
                left["ball"][2] in DIRECT and left.get("review_phase")!="post_goal"):break
        i-=1
    if i>0 and fs[i-1]["live"] and not fs[i]["cut"]:
        old=xy(fs[i-1]["ball"])
        if fs[i-1].get("flight3d") or fs[i-1].get("contact_motion"):return
        while math.dist(old,point)>MAX_STEP*(a-i+1):
            if a>=b-3:return
            a+=1
        for j in range(i,a):
            v=(j-i+1)/(a-i+1)
            path[j]=[*encode(np.array(old)*(1-v)+v*np.asarray(point)),7]
            if j<a and fs[j].get("review_phase")=="post_goal":phases[j]="post_goal"
    return dict(path=path,phases=phases,summary=dict(kind=kind,start=a,held=b,support=n,
                end=c+1,location=list(point),resolution="setup"))


def close_flags(fs,setups):
    for group in clusters((t for t,v in setups.items() if v[2]=="corner"),1):
        a,b=group[0],group[-1]
        if (b-a<7 or b-a>175 or not consecutive(fs,a,b) or
                len({tuple(setups[t][:2]) for t in group})!=1):continue
        support=max(int(setups[t][3]) for t in group)
        if support<8:continue
        yield dict(kind="corner",first=a,last=b,flag=list(setups[a][:2]),count=support)


def corner(fs,proof):
    a,b=proof["first"],proof["last"]
    x,y=proof["flag"]
    n=proof["count"]
    if (x not in (15,207) or y not in (12,116) or not 8<=n<=180 or not 7<=b-a<=175
            or not consecutive(fs,a,b)):raise ValueError("unbound set-piece flag")
    if any(f.get("review_phase")!="corner" for f in fs[a:b+1]):return
    target=xy([x,y])
    changed=sum(f["ball"][2]==7 or math.dist(xy(f["ball"]),target)>2 for f in fs[a:b+1])
    if changed<3:return
    while b-a>8 and b+1<len(fs) and fs[b+1]["live"] and not fs[b+1]["cut"]:
        if math.dist(xy(fs[b+1]["ball"]),target)<=MAX_STEP:break
        # The close shot dissolves into a wide shot without an observed
        # ball. Leave that transfer unresolved, even if the kick is visible.
        for j in range(1,9):
            c=b+j
            if c>=len(fs) or not consecutive(fs,b,c) or fs[c]["ball"][2]!=7:break
            old=xy(fs[c]["ball"])
            if math.dist(old,target)>MAX_STEP*j:continue
            move={i:np.array(target)+(np.array(old)-target)*(i-b)/j for i in range(b+1,c)}
            result=place(fs,a,b,target,"corner",n,move)
            if result:
                for i in move:result["path"][i][2]=7
            return result
        return
    return place(fs,a,b,target,"corner",n)


def viewpoints(fs,rows,model):
    """Wide defending camera. Match assistant, waiting taker and the run-up."""
    found={}
    for t,f in enumerate(fs):
        pose=f.get("camera_pose")
        if (not f["live"] or not pose or min(pose[0],105-pose[0])>9 or
                pose[1]<46.5 or f.get("review_phase")):continue
        sign=-1 if pose[0]<52.5 else 1
        cast=[]
        for x,y,h,q,*_ in rows[5*t+2-t%2][3]:
            if q>=.56 and 400<y<524 and 25<h<65 and 30<sign*(x-480)<285:
                cast.append((x,y,h))
        # The official is immediately outside the arc and the taker is
        # about three metres further along the line. Image geometry is
        # steadier than an extrapolated ground fit at this extreme zoom.
        pairs=[(l,r) for l in cast for r in cast if 64<sign*(r[0]-l[0])<126
               and 4<r[1]-l[1]<35 and 460<l[1]<507 and r[2]>l[2]+3]
        if len(pairs)==1:found[t]=[t,sign,*pairs[0][0],*pairs[0][1]]
    for group in clusters(found,3):
        a,b=group[0],group[-1]
        if len(group)<8 or b-a>120 or not consecutive(fs,a,b):continue
        yield [found[t] for t in group]


def waiting(views):
    data=np.asarray(views)
    if (data.ndim!=2 or data.shape[1]!=8 or not 8<=len(data)<=121 or
            not np.isfinite(data).all() or np.min(np.diff(data[:,0]))<=0 or
            np.max(np.diff(data[:,0]))>3 or len(set(data[:,1]))!=1):return
    _,sign,x,y,h,u,v,k=data.T
    gap=sign*(u-x)
    if (sign[0] not in (-1,1) or np.min(gap)<=64 or np.max(gap)>=126
            or min(y)<458 or max(v)>524 or min(v-y)<4 or max(v-y)>35
            or np.median(k-h)<4 or max(np.std(p) for p in (x,y,u,v))>5.5):return
    return int(sign[0])


def context(fs,proof):
    """Check that the kicking place and following view describe one delivery."""
    a,b=proof["first"],proof["last"]
    if proof.get("pair"):
        pairs=proof["pair"]
        sign=waiting(pairs)
        if not sign or pairs[0][0]!=a or pairs[-1][0]!=b:return
        if not consecutive(fs,a,b):return
        for t,*_ in pairs:
            cam=fs[t].get("camera_pose")
            if not cam or sign*(cam[0]-52.5)<43.4 or cam[1]<46.49:return
        return sign,len(pairs)
    if a<8 or a!=b:return
    src=fs[a-8:a]
    if not all(f.get("review_phase")=="corner" for f in src):return
    f=proof["flag"]
    if f[0] not in (15,207) or f[1]!=116:return
    return (1 if f[0]==207 else -1),8


def serves(fs,rows,model,peaks,setups):
    from .recovery_launch import collect
    for v in viewpoints(fs,rows,model):
        if not waiting(v):continue
        a,b=v[0][0],v[-1][0]
        data=collect(fs,rows,model,peaks,b,min(len(fs)-1,b+35))
        if data:yield dict(kind="delivery",first=a,last=b,pair=v,view=data)
    for proof in close_flags(fs,setups):
        a=proof["last"]+1
        if not (a<len(fs) and proof["flag"][1]==116):continue
        data=collect(fs,rows,model,peaks,a,min(len(fs)-1,a+35))
        if data:yield dict(kind="delivery",first=a,last=a,flag=proof["flag"],view=data)


def delivery(fs,proof):
    from .recovery_launch import takeoffs,fit,redirect
    chk=context(fs,proof)
    if not chk:return
    sign,n=chk
    origin=xy([207 if sign>0 else 15,116])
    a,b=proof["first"],proof["last"]
    view=proof["view"]
    if (view["first"]!=b or not b<view["last"]<=min(len(fs)-1,b+35)
            or not .0002<view["lens"]<.004 or not .2<view["ratio"]<.85):
        raise ValueError("unbound set-piece observation")
    for t,points,phase in takeoffs(view,origin):
        if t>b+11 or t<a+3 or not consecutive(fs,a,t+3):continue
        if any(f.get("review_phase") not in (None,"corner") for f in fs[a:t+1]):continue
        lifted=redirect(fs,view,t,origin,points,phase) or fit(fs,view,t,origin,points,phase)
        if lifted:
            tail={t+i//5:xy(p) for i,p in enumerate(lifted["xyz"]) if i%5==0}
            tail.update(lifted.get("bridge",{}))
            r=place(fs,a,t,origin,"corner",n,tail)
            if r:
                r["lift"]=lifted
                r["summary"]["resolution"]="two arcs" if "redirected" in lifted else "aerial"
                return r
        # A visible launch does not prove a landing or height. Join only to a
        # moving camera measurement along this same departure, preserving
        # height ambiguity and suppressing individual contact credit.
        if not proof.get("pair"):continue
        for u in range(1,4):
            q=fs[t+u]["ball"]
            if q[2] not in DIRECT or math.dist(xy(q),points[u-1])>1.3:continue
            if math.dist(xy(q),origin)>=u*MAX_STEP:continue
            tail={t+j:(np.array(origin)+(np.array(xy(q))-origin)*j/u).tolist() for j in range(1,u)}
            r=place(fs,a,t,origin,"corner",n,tail)
            if r:
                r["summary"]["resolution"]="departure"
                return r


from .recovery_throw import plan as throw_in
from .recovery_spot import solve as front_kick
from .recovery_placed import solve as placed
from .recovery_short_throw import solve as short_throw
HANDLERS={"penalty":scored,"corner":corner,"kickoff":kickoff,"delivery":delivery,"throw_in":throw_in,
          "front_kick":front_kick,"placed":placed,"short_throw":short_throw}
KEYS=("placement_prior","placement_proof","placement_check")
REVISED=("ball","motion30","review_phase","flight3d","reset_link","reset_flow","team","other")


def proposal(fs,proof):
    kind=proof["kind"]
    if kind not in HANDLERS or not 0<=proof["first"]<=proof["last"]<len(fs):
        raise ValueError("invalid set-piece proof")
    result=HANDLERS[kind](fs,proof)
    if not result:return
    path=result["path"]
    a,b=min(path),max(path)
    if not consecutive(fs,a,b) or len(path)!=b-a+1:return
    if any(not np.isfinite(p).all() for p in path.values()):return
    if any(math.dist(xy(path[i]),xy(path[i+1]))>7.385 for i in range(a,b)):return
    if a and not fs[a]["cut"] and fs[a-1]["live"] and math.dist(xy(fs[a-1]["ball"]),xy(path[a]))>7.385:return
    if b+1<len(fs) and fs[b+1]["live"] and not fs[b+1]["cut"]:
        if math.dist(xy(fs[b+1]["ball"]),xy(path[b]))>7.385:return
    affected=set(path)|set(result["phases"])|{proof["first"]}
    if exit_path:=result.get("return"):
        affected.update(range(exit_path["first"]-1,exit_path["last"]+1))
    if a and not fs[a]["cut"] and fs[a-1]["live"] and any(j==22 for j,_ in fs[a-1].get("motion30",())):
        affected.add(a-1)
    if b+1<len(fs) and fs[b+1].get("reset_flow"):affected.add(b+1)
    if any("placement_prior" in fs[i] for i in affected):return
    result["affected"]=sorted(affected)
    return result


def apply(fs,proof,result):
    path=result["path"]
    arc=result.get("lift")
    for t in result["affected"]:
        f=fs[t].copy()
        f["placement_prior"]={k:f[k] for k in REVISED if k in f and (k not in SIDES or result.get("return"))}
        if exit_path:=result.get("return"):
            j=exit_path["slot"]
            if exit_path["first"]-1<=t<=exit_path["last"]:
                if "motion30" in f:f["motion30"]=[entry for entry in f["motion30"] if entry[0]!=j]
                if t>=exit_path["first"]:
                    side=SIDES[j//11]
                    f[side]=f[side].copy()
                    old=f[side][j%11]
                    if old[3] in DIRECT:raise ValueError("attempted to move a measured thrower")
                    p=exit_path["coordinates"][t-exit_path["first"]]
                    f[side][j%11]=[old[0],*p,6,*old[4:]]
        if t==proof["first"]:
            f["placement_proof"]=proof
            f["placement_check"]=dict(result["summary"])
            if arc:
                f["placement_check"]["flight"]={k:v for k,v in arc.items() if k not in ("xyz","bridge")}
        if t in result["phases"]:f["review_phase"]=result["phases"][t]
        if t in path:f["ball"]=path[t]
        if "motion30" in f and (t in path or t+1 in path and not fs[t+1]["cut"]):
            f["motion30"]=[r for r in f["motion30"] if r[0]!=22]
        if arc and arc["first"]<=t<=arc["last"]:
            cut=arc.get("redirected",arc["last"]+1)
            k=5*(t-arc["first"])
            x,y,z=arc["xyz"][k]
            f["ball"]=[x,y,6]
            f["flight3d"]=dict(z=z,gravity=arc["gravity"] if t<cut else arc["second_gravity"],
                               anchors=arc["anchors"],delivery=[arc["first"],arc["last"]],uncertain=True)
            if t<arc["last"]:
                f["flight3d"]["samples"]=arc["xyz"][k+1:k+5]
                f.setdefault("motion30",[]).append([22,[p[:2]for p in arc["xyz"][k+1:k+5]]])
        fs[t]=f
    for t in result["affected"]:
        if fs[t].get("reset_flow"):
            from .state_reset_links import solve
            link=solve(fs,t,fs[t]["reset_flow"])
            if link:fs[t]["reset_link"]=link
            else:
                fs[t].pop("reset_link",None)
                fs[t].pop("reset_flow",None)


def recover(fs,rows,model,field,setups,instruments,changes,peaks,*,spot=None,clock=None):
    from .recovery_throw import proofs as throw_proofs
    from .recovery_spot import proposals as kicks
    from .recovery_placed import proposals as placements
    from .recovery_short_throw import releases as short_throws
    stats=Counter()
    proofs=[*midfields(fs,rows,model,field),*frontal(fs,instruments,changes),*close_flags(fs,setups),
            *serves(fs,rows,model,peaks,setups),*throw_proofs(fs,rows,model,peaks),
            *kicks(fs,spot,instruments,peaks[1]),*placements(fs,rows,model,clock),
            *short_throws(fs,rows,model,clock)]
    for proof in sorted(proofs,key=lambda p:p["first"]):
        stats["checked"]+=1
        result=proposal(fs,proof)
        if not result:continue
        kind=proof["kind"]
        stats[kind]+=1
        stats["prior_unresolved"]+=sum(fs[t]["ball"][2]==7 for t in result["path"])
        stats["still_unresolved"]+=sum(p[2]==7 for p in result["path"].values())
        if arc:=result.get("lift"):
            stats.update(arcs=1,redirects=int("redirected" in arc),before=arc["before"][0],
                         after=arc["after"][0],tested=arc["after"][1])
        apply(fs,proof,result)
    return stats


def restore_and_check(frames):
    if not any(any(key in f for key in KEYS) for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "placement_proof" in f:
            if f["placement_proof"]["first"]!=t:raise ValueError("misplaced restart")
            proofs.append(f["placement_proof"])
        if any(k in f for k in KEYS):
            f=f.copy()
            prior=f.pop("placement_prior",{})
            if set(prior)-set(REVISED) or "ball" not in prior:raise ValueError("unbound restart")
            for key in REVISED+KEYS:
                if key not in SIDES or key in prior:f.pop(key,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        result=proposal(replay,proof)
        if not result:raise ValueError("unconfirmed set piece")
        apply(replay,proof,result)
    if replay!=frames:raise ValueError("altered restart reconstruction")
    return base
