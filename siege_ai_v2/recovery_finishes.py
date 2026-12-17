"""Locate the scoring window before a confirmed change of score.

The mini-map often fades on a goal. Other events can hide it too. Require
the same end of the field and a directed ball path or a recognised penalty.
The position in the net, final touch and player name remain separate issues.
Do not invent a crossing from the scoreboard alone.
"""
from collections import Counter
import math
import numpy as np
from .recovery_air import baseline,rays,select,evaluate,solve_linear
from .recovery_gameplay import dots
from .recovery_launch import collect
from .recovery_phases import clusters
from .scouting_actions import xy,DIRECT


def drop(counts,penalty=False):
    """Support on both sides before a sustained simultaneous disappearance."""
    if len(counts)!=10:return
    q=np.asarray(counts)
    if q.shape!=(10,2) or not np.isfinite(q).all() or np.min(q)<0:return
    before=np.minimum(22,q[:5].sum(1))
    after=q[5:].sum(1)
    if (min(np.median(q[:5],axis=0))<(3 if penalty else 4) or np.median(before)<11
            or np.median(after)>3 or max(after[1:])>7 or np.mean(after)>4.4
            or np.mean(before)-np.mean(after)<8 or before[-1]<max(3,after[0])):return
    return float((before.mean()-after.mean())*(.8 if before[-1]<8 else 1.))


def search(fs,last,event):
    """Cross a long pause only when OCR resumes just after it."""
    lo=event-89
    for run in clusters((t for t in range(max(0,event-780),event) if not fs[t]["live"]),1):
        if len(run)>36 and event-run[-1]<34:lo=min(lo,run[0]-90)
    return range(max(7,lo,last+1),min(len(fs)-5,event+1))


def strikes(fs,view,side,fade):
    """A fast projection towards the goal, ignoring the stationary penalty mark.

    Fit offsets 0, 2 and 4 of each five source frames. Check the other
    offsets once on the selected trajectory. No precise altitude is needed
    to distinguish a shot travelling into the goal from the penalty mark.
    """
    if not view or not view["pixels"]:return
    raw=rays(view)
    start=view["first"]
    anchor=(fade-start)*5
    line=105. if side==1 else 0.
    local=np.c_[side*(line-raw[:,5]),raw[:,6]]
    ok=((local[:,0]>-2)&(local[:,0]<19)&(local[:,1]>14)&(local[:,1]<54)&
        (raw[:,0]<=anchor+3)&(raw[:,4]>0))
    train=ok&np.isin(raw[:,0]%5,(0,2,4))
    q=raw[train]
    ps=local[train]
    if len(ps)<5:return
    ts=q[:,0]
    best=None
    seeds=set()
    # Candidate consensus is over distinct source frames, not the number
    # of detections in a crowded goal mouth.
    for j in np.flatnonzero((ps[:,0]<3.65)&(ts>=anchor-22)&(ps[:,1]>21)&(ps[:,1]<40.2)):
        for i in np.flatnonzero((ts<=ts[j]-5)&(ts>=ts[j]-23)&(ps[:,0]>=ps[j,0]+2.9)):
            v=(ps[j]-ps[i])/(ts[j]-ts[i])
            if not -.26>v[0]>-1.49 or np.linalg.norm(v)>1.65:continue
            cross=ts[j]-ps[j,0]/v[0]
            y=ps[j,1]+v[1]*(cross-ts[j])
            if not anchor-19<cross<anchor+3 or not 21<y<39:continue
            seed=tuple(np.round([cross,y,*list(v*12)]).astype(int))
            if seed in seeds:continue
            seeds.add(seed)
            s=ps[j]-v*ts[j]
            err=np.linalg.norm(ps-s-ts[:,None]*v,axis=1)
            ids=select(q,err+.55*(1.-q[:,3]),1.2)
            ids=ids[(ts[ids]<=cross+2)&(ts[ids]>=cross-24)]
            if len(ids)<4:continue
            if np.max(np.diff(ts[ids]))>6:continue
            B=np.c_[np.ones(len(ids)),ts[ids]]
            s,v=solve_linear(B,ps[ids],q[ids,3]**2)
            if not -.25>v[0]>-1.5 or np.linalg.norm(v)>1.65:continue
            cross=-s[0]/v[0]
            y=s[1]+v[1]*cross
            first=int(ts[ids[0]])
            if (not anchor-19<cross<anchor+3 or not 21<y<39 or cross>ts[ids[-1]]+5 or
                    cross-first<6 or cross-first>26 or ps[ids[0],0]<3.35):continue
            err=np.linalg.norm(ps[ids]-s-ts[ids,None]*v,axis=1)
            if np.median(err)>.56:continue
            score=float(np.sum((1.3-np.minimum(1.3,err))*q[ids,3])-.13*abs(cross-anchor+6))
            if best is None or score>best[0]:best=score,s,v,cross,first,ids
    if best is None:return
    _,s,v,cross,first,ids=best
    test=raw[(~train)&ok&(raw[:,3]>=.62)&(raw[:,0]>=first)&(raw[:,0]<=cross+.6)]
    if not len(test):return
    path=baseline(fs,start,view["last"])
    old=evaluate(view,test,path)
    t=np.arange(len(path))
    projection=s+t[:,None]*v
    path[:,0]=line-side*projection[:,0]
    path[:,1]=projection[:,1]
    path[:,2]=0
    check=evaluate(view,test,path)
    if check[0]<max(2,.52*check[1]) or check[-1]>19:return
    # Represent the height/depth ambiguity by a family of ground tracks.
    # Limit the crossing to the inside of the posts with a calibration
    # margin. The depth of a ball seen only from above stays uncertain.
    y=float(s[1]+v[1]*cross)
    slope=np.median(q[ids,7:9],axis=0)
    if not 1.3<slope[1]<5:return
    zlo=max(.08,(29.8-y)/slope[1])
    zhi=min(2.5,(38.2-y)/slope[1])
    if zlo>zhi:return
    interval=[round(float(y+z*slope[1]),2) for z in (zlo,zhi)]
    return dict(first30=int(start*5+first),cross30=round(float(start*5+cross),2),
                y_range=interval,training=len(ids),before=old,after=check,
                direction=side,delta=np.array([-side*v[0],v[1]]).round(5).tolist(),
                at_line=[line,round(y,3)],ray=slope.round(5).tolist())


def candidates(fs,rows,model,peaks,changes,region):
    counts={}
    def population(t):
        if t not in counts:counts[t]=[len(v)for v in dots(peaks[t])]
        return counts[t]
    last=-1
    for change in changes:
        event=round(float(change["timestamp_s"])*6)
        if not (0<=event<len(fs) and change.get("score")):continue
        periods=search(fs,last,event)
        prev=last
        last=event
        score=change["score"]
        kicks=[f["placement_check"] for f in fs[max(0,event-176):event]
               if f.get("placement_check",{}).get("front_camera")
               and f["placement_check"]["score_read"]==event and f["placement_check"]["display"]==score]
        # A foul in the box may hide the map in the same way as a goal.
        # A confirmed subsequent penalty supersedes that earlier candidate.
        if kicks:
            if len(kicks)==1:
                pen=kicks[0]
                proof=dict(read=event,display=score,fade=pen["fade"],earlier=prev,
                           side=1 if pen["location"][0]>52 else -1,front=pen["start"])
                result=resolve(fs,proof)
                if result:yield proof,result
            continue
        prior=next((x for x in region if x["display"]==score and x["read"]==event),None)
        spots={}
        for i in periods:
            if not all(f["live"] and not f.get("cut") for f in fs[i-5:i]):continue
            counts10=[population(t) for t in range(i-5,i+5)]
            strength=drop(counts10,fs[i-2].get("review_phase")=="penalty_kick")
            if strength:spots[i]=(strength,counts10)
        values=[]
        for run in clusters(spots,3):
            i=max(run,key=lambda t:spots[t][0])
            strength,counts10=spots[i]
            pen=next((f["placement_check"] for f in fs[max(0,i-90):i]
                      if f.get("placement_check",{}).get("kind")=="penalty"
                      and abs(f["placement_check"]["held"]+3-i)<8),None)
            cams=[f["camera_pose"][0] for f in fs[i-5:i] if f.get("camera_pose")]
            if not pen and (len(cams)<3 or 21<np.median(cams)<84):continue
            side=(1 if pen["location"][0]>52 else -1) if pen else (1 if np.median(cams)>52.5 else -1)
            a=i-5
            while a>0 and i-a<10 and fs[a-1]["live"] and not fs[a]["cut"]:a-=1
            b=i-1
            while b+1<len(fs) and b<i+2 and fs[b+1]["live"] and not fs[b+1]["cut"]:b+=1
            view=collect(fs,rows,model,None,a,b)
            proof=dict(read=event,display=score,fade=i,population=counts10,side=side,
                       camera=view,earlier=prev,penalty=pen and pen["held"],prior=prior)
            result=resolve(fs,proof)
            if result:values.append((proof,result))
        # Two different plausible finishes for the same change of score
        # are not a basis for a precise claim.
        if len(values)==1:yield values[0]
        elif prior:
            yield None,dict(display=score,read=event,at=prior["crossing"],basis="tracked",
                            after=prior["start"],until=prior["end"])


def resolve(fs,proof):
    i=proof["fade"]
    side=proof["side"]
    event=proof["read"]
    if "front" in proof:
        start=proof["front"]
        if not (proof["earlier"]<start<i<=event<len(fs)):return
        check=fs[start].get("placement_check",{})
        if (not check.get("front_camera") or check.get("kind")!="penalty"
                or check["display"]!=proof["display"] or check["score_read"]!=event
                or check["fade"]!=i or side!=(1 if check["location"][0]>52 else -1)):return
        at=check["held"]+3
        if not (start<at<=event and fs[at].get("review_phase")=="penalty_kick"):return
        until=check["end"]
        for j in range(until,min(len(fs),event+54)):
            f=fs[j]
            if not f["live"] or f.get("restart") or f.get("stop") or f.get("review_phase"):break
            cam=f.get("camera_pose")
            if cam and abs(cam[0]-52.5)<9:break
            until=j+1
        return dict(display=proof["display"],read=event,at=at,after=at+1,until=until,
                    basis="penalty",fade=i,side=side,shot=None)
    if i not in search(fs,proof["earlier"],event) or not drop(
            proof["population"],proof.get("penalty") is not None):return
    if not all(f["live"] and not f.get("cut") for f in fs[i-5:i]):return
    pen=proof.get("penalty")
    prior=proof.get("prior")
    if pen is not None:
        match=[f["placement_check"] for f in fs[max(0,i-90):i]
               if f.get("placement_check",{}).get("kind")=="penalty" and f["placement_check"]["held"]==pen]
        if len(match)!=1 or abs(pen+3-i)>=8:return
        at=pen+3
        basis="penalty"
        strike=None
    else:
        cams=[f["camera_pose"][0] for f in fs[i-5:i] if f.get("camera_pose")]
        if len(cams)<3 or side not in (-1,1) or side*(np.median(cams)-52.5)<31.5:return
        view=proof["camera"]
        if not view or not i-10<=view["first"]<=i-5 or not i-1<=view["last"]<=i+2:return
        if not (0<=view["first"]<view["last"]<len(fs) and .0002<view["lens"]<.004 and
                .2<view["ratio"]<.85):return
        strike=strikes(fs,view,side,i)
        near=[t for t in range(i-6,i+1) if fs[t]["live"] and fs[t]["ball"][2] in DIRECT and
              math.dist(xy(fs[t]["ball"]),[105 if side==1 else 0,34])<6.]
        if strike:
            at=round(strike["cross30"]/5)
            basis="projection"
        elif prior and abs(prior["crossing"]-i)<=9:
            at=prior["crossing"]
            basis="tracked"
        elif near:
            at=min(near,key=lambda t:math.dist(xy(fs[t]["ball"]),[105 if side==1 else 0,34]))
            basis="area"
        else:return
    if not (0<=at<len(fs) and fs[at]["live"] and at<=event):return
    after=max(at+1,i-1)
    if basis in ("tracked","area"):
        after=max(at+2,i)
        if prior and abs(prior["crossing"]-i)<=9:after=max(after,prior["start"])
    until=after
    for j in range(after,min(len(fs),after+54)):
        f=fs[j]
        if not f["live"] or f.get("stop") or f.get("restart") or f.get("review_phase") not in (None,"post_goal"):break
        cam=f.get("camera_pose")
        if cam and side*(cam[0]-52.5)<21:break
        if j>i and f.get("cut") and j>=event+4:break
        until=j+1
    return dict(display=proof["display"],read=event,at=at,after=after,until=until,
                basis=basis,fade=i,side=side,shot=strike)

def footprint(r):
    """Use a family of camera-consistent heights at the line.

    The centre of that family is a display estimate. No contact follows
    from the estimate. The full feasible interval travels with the shot.
    """
    s=r["shot"]
    if not s or s["after"][-1]>s["before"][-1]-5.:return {}
    # Do not disturb an already supported trajectory on little evidence.
    a=math.ceil(s["first30"]/5)
    b=r["at"]
    if b<=a:return {}
    goal=np.array([s["at_line"][0],np.mean(s["y_range"])])
    end_z=(goal[1]-s["at_line"][1])/s["ray"][1]
    result={}
    for t in range(a,b+1):
        gap=min(0.,t*5-s["cross30"]) if t<b else 0.
        elapsed=(t-a)/(b-a)
        z=.45*(1-elapsed)+end_z*elapsed+4.905*(b-a)**2/36.*elapsed*(1-elapsed)
        x=goal[0]+s["delta"][0]*gap+s["ray"][0]*(z-end_z)
        y=s["at_line"][1]+s["delta"][1]*gap+s["ray"][1]*z
        point=np.array([x,y])
        if t>a and math.dist(point,result[t-1])>7.23:return {}
        if not (-.5<=x<=105.5 and 0<=y<=68):return {}
        result[t]=point
    return result


def safe(f):
    return not any(f.get(k) for k in ("flight3d","contact_motion","placement_prior","net_fit",
                                        "reset_flow","reset_link","finish_prior","goal_region","stop"))


def joined(fs,r):
    """Restore a false penalty-mark return only if the entry and exit fit."""
    core=footprint(r)
    if not core:return {}
    a,b=min(core),max(core)
    if not (a>0 and b+1<len(fs)):return {}
    shift={t:math.dist(xy(fs[t]["ball"]),q)for t,q in core.items()}
    if max(shift.values())<2.8:return {}
    for t in core:
        f=fs[t]
        if (not safe(f) or not f["live"] or f.get("cut") or f.get("review_phase")
                or f["ball"][2] in (1,3) and shift[t]>2.5):return {}
    changes={t:(p,6) for t,p in core.items()}
    # A reset or fixed direct reading is an endpoint, never something to
    # move just to make a bridge. Gaps bridged to the net stay uncertain.
    for sign,edge in ((-1,a),(1,b)):
        for length in range(1,10):
            i=edge+sign*length
            if (not 0<=i<len(fs) or not fs[i]["live"] or fs[max(i,i-sign)].get("cut")):
                if length>1:return {}
                break
            old=xy(fs[i]["ball"])
            if math.dist(old,core[edge])<=7.30*length:
                for step in range(1,length):
                    t=edge+sign*step
                    p=core[edge]+(np.array(old)-core[edge])*(step/length)
                    changes[t]=(p,7)
                break
            if (not safe(fs[i]) or fs[i]["ball"][2] in DIRECT or
                    sign>0 and i>=r["until"] or sign<0 and fs[i].get("review_phase")):return {}
        else:return {}
    a,b=min(changes),max(changes)
    if not (safe(fs[a-1]) and safe(fs[b+1])):return {}
    if (a>1 and fs[a-2].get("reset_flow")) or (b+2<len(fs) and fs[b+2].get("reset_flow")):return {}
    return changes


FIELDS=("review_phase","ball","motion30")
KEYS=("finish_prior","finish_proof","finish_check")


def apply(fs,proof,r):
    from .recovery_routes import encode
    changed=joined(fs,r)
    goal=r["at"]
    affected={goal,*changed}
    if changed:affected.add(min(changed)-1)
    phases=[i for i in range(r["after"],r["until"]) if not fs[i].get("review_phase")]
    affected.update(phases)
    if any("finish_prior" in fs[i] for i in affected):
        raise ValueError("two scores overlap")
    summary=dict(r,adjusted=len(changed))
    for t in affected:
        f=fs[t].copy()
        f["finish_prior"]={k:f[k] for k in FIELDS if k in f}
        if t==goal:
            f["finish_check"]=summary
            f["finish_proof"]=proof
        if t in phases:f["review_phase"]="post_goal"
        if t in changed:
            point,source=changed[t]
            f["ball"]=[*encode(point),source]
        if "motion30" in f and (t in changed or t+1 in changed):
            f["motion30"]=[entry for entry in f["motion30"] if entry[0]!=22]
        fs[t]=f
    return summary


def recover(d,rows,peaks,changes):
    fs=d["frames"]
    stats=Counter(changes=len(changes))
    finishes=[]
    for proof,result in candidates(fs,rows,d["projection_model"],peaks,changes,d["phases"]["goals"]):
        if proof:result=apply(fs,proof,result)
        finishes.append(result)
        stats[result["basis"]]+=1
        stats["located"]+=1
        if result.get("adjusted"):stats["replaced"]+=1
        if shot:=result.get("shot"):
            stats.update(before=shot["before"][0],after=shot["after"][0],tested=shot["after"][1])
    d["phases"]["finishes"]=finishes
    return stats


def restore_and_check(frames):
    if not any(any(key in f for key in KEYS) for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "finish_proof" in f:proofs.append((t,f["finish_proof"]))
        if any(k in f for k in KEYS):
            f=f.copy()
            prior=f.pop("finish_prior",{})
            if "ball" not in prior or set(prior)-set(FIELDS):raise ValueError("incomplete scoring window")
            for key in FIELDS+KEYS:f.pop(key,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for t,proof in proofs:
        value=resolve(replay,proof)
        if not value or value["at"]!=t:raise ValueError("unbound scoring window")
        apply(replay,proof,value)
    if replay!=frames:raise ValueError("altered scoring window")
    return base
