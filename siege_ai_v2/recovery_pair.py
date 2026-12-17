"""Reassociate two close teammates from independently visible feet.

A collapsed pair is a proposal only. Fit both paths simultaneously, compare
both possible exits and check the withheld 15 Hz feet between control samples.
Leave the original solution untouched if either shirt, body or exit is ambiguous.
"""
from collections import Counter
from itertools import permutations
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .continuous_replay import shots
from .scouting_contacts import body_pixel
from .scouting_actions import position,boundary,SIDES
from .state_geometry import METRES,ORIGIN
from .anonymous_projection import rectify


def index(t):
    return t*5+2-t%2


def attempts(frames):
    """Propose sustained near-collisions, with two distinct stable cameras at both ends."""
    for lo,hi in shots(frames):
        if hi-lo<6:continue
        for side,key in enumerate(SIDES):
            points=np.array([[p[1:4] for p in f[key]] for f in frames[lo:hi]])
            pos=points[:,:,:2]*METRES
            j,k=np.triu_indices(11,1)
            gaps=np.linalg.norm(pos[:,j]-pos[:,k],axis=2)
            near=(gaps<1.10)&((points[:,j,2]!=4)|(points[:,k,2]!=4))
            for col in np.flatnonzero(near.any(0)):
                ticks=np.flatnonzero(near[:,col])
                for run in np.split(ticks,np.where(np.diff(ticks)>3)[0]+1):
                    if len(run)<2 and gaps[run[0],col]>.52:continue
                    pair=[int(j[col]),int(k[col])]
                    def anchor(u):
                        return (0<=u<len(pos) and gaps[u,col]>=2.0
                                and (points[u,pair,2]==4).all())
                    a=next((x for x in range(int(run[0])-1,int(run[0])-10,-1)
                            if anchor(x) and anchor(x-1)),None)
                    b=next((x for x in range(int(run[-1])+1,int(run[-1])+10)
                            if anchor(x) and anchor(x+1)),None)
                    if a is None or b is None or not 2<=b-a<=14:continue
                    if any(boundary(f) or f.get("supplemental_pose") or f.get("kick_view")
                           or f.get("goal_region") or f.get("fade") or not f.get("camera_pose")
                           or not f.get("transform") for f in frames[lo+a-1:lo+b+2]):continue
                    yield lo+a,lo+b,[p+side*11 for p in pair]


def kit_filter(bodies,kits,side,threshold=.58):
    if not bodies:return []
    x=np.asarray(bodies)
    if x.shape[1]!=7:return []
    cost=cdist(x[:,4:],kits)
    ok=(x[:,3]>=threshold)&(x[:,2]>=12)&(cost[:,side]<88)&(cost[:,side]+19<cost[:,1-side])
    return [bodies[i] for i in np.flatnonzero(ok)]


def collect(frames,rows,model,kits,a,b,slots):
    """Bind the camera observations to source timestamps and the two boundary tracks."""
    if index(b)>=len(rows):return
    side=slots[0]//11
    bodies=[kit_filter(rows[i][3],kits,side) for i in range(index(a),index(b)+1,2)]
    if not all(len(bodies[(index(t)-index(a))//2])>=2 for t in range(a,b+1)):return
    return dict(first=a,last=b,slots=slots,model=model,
                bodies=[[[float(v) for v in x[:4]] for x in row] for row in bodies])


def cost_steps(left,right,previous,tick):
    # Body detections sit on the even 30 Hz frames. A step spanning six
    # source images is 50% longer than the adjacent four-image step.
    dt=(index(tick)-index(tick-1))/5
    before=(index(tick-1)-index(tick-2))/5
    velocity=right-left
    accel=velocity/dt-(left-previous)/before
    step=np.linalg.norm(velocity,axis=1)
    speed=step/dt
    if step.max()>2.98 or speed.max()>2.88 or np.linalg.norm(accel,axis=1).max()>2.8:return
    return float(.17*(speed**2).sum()+.85*(accel**2).sum())


def best_path(states,before,after,first,swap=False):
    """Second-order dynamic programming. Each state holds a pair of different bodies."""
    start=states[0][0][0]
    dest=states[-1][0][0]
    if swap:
        dest=dest[::-1]
        after=after[::-1]
    pool={(0,0):(0.,before,start,[])}
    for tick,options in enumerate([*states[1:-1],[(dest,0,None)],[(after,0,None)]],first+1):
        new={}
        for (_,prev_id),(cost,prev,p,path) in pool.items():
            for i,(q,penalty,ids) in enumerate(options):
                motion=cost_steps(p,q,prev,tick)
                if motion is None:continue
                total=cost+penalty+motion
                if (prev_id,i) not in new or total<new[prev_id,i][0]:
                    new[prev_id,i]=(total,p,q,path+[ids])
        pool=new
        if not pool:return
    winner=min(pool.values(),key=lambda x:x[0])
    return winner[0],winner[3][:-2]


def visible(checks,points,limit=14):
    """Score only the interleaved body detections unseen by path selection."""
    hits=0
    residual=0.
    total=0
    for (a,b,phase),row in checks:
        projected=(1-phase)*points[a]+phase*points[b]
        feet=np.asarray(row,float).reshape(-1,4)[:,:2]
        cost=cdist(projected,feet)
        ii,jj=linear_sum_assignment(np.minimum(cost,limit*1.6))
        d=cost[ii,jj]
        total+=2
        hits+=int((d<limit).sum())
        residual+=float(np.minimum(d,limit*1.6).sum()+(2-len(ii))*limit*1.6)
    return hits,total,round(residual/max(total,1),2)


def solve(frames,proof):
    a,b,pair,model=(proof[k] for k in ("first","last","slots","model"))
    if (not 1<=a<b<len(frames)-1 or not 2<=b-a<=14 or len(pair)!=2
        or not 0<=pair[0]<pair[1]<22 or pair[0]//11!=pair[1]//11
        or len(proof["bodies"])!=(index(b)-index(a))//2+1):return
    if any(not f["live"] or f.get("cut") or boundary(f) or not f.get("transform")
           or f.get("supplemental_pose") for f in frames[a:b+2]):return
    def pos(t):return np.array([position(frames[t],j) for j in pair])
    def pixels(t):return np.array([body_pixel(frames[t],model,j) for j in pair])
    def feet(i):return proof["bodies"][(i-index(a))//2]
    base=np.array([pos(t) for t in range(a,b+1)])
    old=np.array([pixels(t) for t in range(a,b+1)])
    if np.min(np.linalg.norm(base[:,0]-base[:,1],axis=1))>1.10:return
    states=[]
    checks=[]
    samples=[]
    for t in range(a,b+1):
        f=frames[t]
        raw=np.asarray(feet(index(t)),float)
        if len(raw)<2 or raw.shape[1]!=4 or not np.isfinite(raw).all():return
        scale,origin=f["transform"][:2]
        xy=rectify(raw[:,:2],model["lens"],model["ratio"])*scale+origin
        ground=(xy-ORIGIN)*METRES
        samples.append((xy,raw))
        if t<b:
            for i in range(index(t)+2,index(t+1),2):
                checks.append(((t-a,t+1-a,(i-index(t))/(index(t+1)-index(t))),feet(i)))
        if t in (a,b):
            d=cdist(old[t-a],raw[:,:2])
            if d.min(1).max()>2 or d.argmin(1)[0]==d.argmin(1)[1]:return
            states.append([(pos(t),0,None)])
            continue
        u=(t-a)/(b-a)
        pred=(1-u)*base[0]+u*base[-1]
        cost=cdist(pred,ground)
        radius=min(4.5,1.35+1.4*min(t-a,b-t))
        side=pair[0]//11
        other=np.array([position(f,j) for j in range(side*11,side*11+11) if j not in pair
                        and f[SIDES[side]][j%11][3] in (1,3,4)]).reshape(-1,2)
        isolated=(cdist(ground,other).min(1,initial=99)>.74)
        good=isolated&(cost.min(0)<=radius)&(raw[:,3]>=.60)
        ids=sorted(np.flatnonzero(good),key=lambda j:cost[:,j].min())[:6]
        options=[]
        for i,j in permutations(ids,2):
            if max(cost[0,i],cost[1,j])>radius:continue
            if np.linalg.norm(ground[i]-ground[j])<.9:continue
            q=ground[[i,j]]
            penalty=.14*(cost[0,i]**2+cost[1,j]**2)+1.4*(2-raw[i,3]-raw[j,3])
            options.append((q,float(penalty),[int(i),int(j)]))
        if not options:return
        states.append(options)
    winner=best_path(states,pos(a-1),pos(b+1),a)
    if not winner:return
    other=best_path(states,pos(a-1),pos(b+1),a,True)
    if other and other[0]-winner[0]<4:return
    ids=winner[1]
    new=old.copy()
    points=[]
    for i,choice in enumerate(ids,1):
        xy,raw=samples[i]
        pts=xy[choice]
        if np.any(pts<[12,8]) or np.any(pts>[211,119]):return
        new[i]=raw[choice,:2]
        points.append(pts.round(3).tolist())
    original=visible(checks,old)
    repaired=visible(checks,new)
    # A convincing improvement must generalize to held-back images in the gap.
    if (repaired[0]<.72*repaired[1] or repaired[0]<original[0]+2
            or repaired[2]>original[2]-1.5 or repaired[2]>10):return
    return dict(xy=points,indices=ids,before=original,after=repaired,
                margin=round(other[0]-winner[0],2) if other else None)


def apply(frames,proof,result):
    a,b,pair=proof["first"],proof["last"],proof["slots"]
    key=SIDES[pair[0]//11]
    for t in range(a,b):
        old=frames[t]
        backup={k:old[k] for k in (key,"motion30") if k in old}
        f=dict(old,pair_prior=backup,motion30=[p for p in old.get("motion30",()) if p[0] not in pair])
        if t==a:
            f["pair_proof"]=proof
            f["pair_check"]=dict(result,before=list(result["before"]),after=list(result["after"]))
        else:
            f[key]=old[key].copy()
            for slot,xy in zip(pair,result["xy"][t-a-1]):
                p=old[key][slot%11]
                f[key][slot%11]=[p[0],*xy,4,*p[4:]]
        frames[t]=f


def recover(frames,rows,model,kits):
    stats=Counter()
    if kits is None:return stats
    taken=set()
    for a,b,slots in list(attempts(frames)):
        if any(t in taken for t in range(a-1,b+2)):continue
        stats["pair_candidates"]+=1
        proof=collect(frames,rows,model,kits,a,b,slots)
        if not proof:continue
        result=solve(frames,proof)
        if not result:continue
        apply(frames,proof,result)
        taken.update(range(a,b+1))
        stats.update(pair_repairs=1,pair_positions=2*(b-a-1),
                     pair_before=result["before"][0],pair_after=result["after"][0],
                     pair_tests=result["after"][1])
    return stats


def restore_and_check(frames):
    if not any("pair_prior" in f or "pair_proof" in f for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "pair_proof" in f:
            if f["pair_proof"]["first"]!=t:raise ValueError("unbound track repair")
            proofs.append(f["pair_proof"])
        if "pair_prior" in f:
            f=f.copy()
            del f["motion30"]
            f.pop("pair_proof",None)
            f.pop("pair_check",None)
            f.update(f.pop("pair_prior"))
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        result=solve(replay,proof)
        if not result:raise ValueError("unsupported player pair")
        apply(replay,proof,result)
    if replay!=frames:raise ValueError("player repair was altered")
    return base
