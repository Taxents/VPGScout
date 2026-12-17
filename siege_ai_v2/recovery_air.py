"""Fit and independently check short 3D flight segments on the 30 Hz clock.

Coordinates are metres. A camera measurement is a ray, never a ground anchor
during a flight. Fit only offsets 0, 2 and 4 relative to each 6 Hz centre.
Offsets 1 and 3 arbitrate against the original display and the flat solution.
Those offsets are temporal consistency tests, not independent ground truth.
"""
from collections import Counter
import math
import numpy as np
from .continuous_replay import shots
from .scouting_actions import xy
from .state_geometry import Pose,ORIGIN,METRES
from .recovery_routes import camera
from .replay_motion import distance


def height(f):
    return float((f.get("flight3d") or {}).get("z",0.))


def observed(f):
    """Only direct radar points constrain a ground footprint in mid-air."""
    b=f["ball"]
    if b[2]==1:return xy(b)
    prior=(f.get("reconstruction",{}).get("22") or {}).get("previous")
    if prior and len(prior)==3 and prior[2]==1:return xy(prior)


def still(frames,t):
    if t<4:return
    history=frames[t-4:t+1]
    if any(not f["live"] or f.get("cut") or f["ball"][2]==7 for f in history):return
    p=np.asarray([xy(f["ball"]) for f in history if f["ball"][2] in (1,3,4)])
    if len(p)<3:return
    centre=np.median(p,axis=0)
    if np.max(np.linalg.norm(p-centre,axis=1))>1.8:return
    if sum(np.linalg.norm(pt-centre)<.9 for pt in p)<3:return
    return centre.round(4).tolist()


def turn(frames,t,lo,hi):
    if not lo+2<=t<hi-2:return False
    if frames[t]["ball"][2]!=1:return False
    indices=(t-2,t-1,t,t+1,t+2)
    if not all(frames[i]["ball"][2]==1 for i in indices):return False
    p=np.asarray([xy(frames[i]["ball"]) for i in indices])
    a,b=p[2]-p[0],p[4]-p[2]
    na,nb=np.linalg.norm(a),np.linalg.norm(b)
    return bool(na>2.6 and (nb<1.5 or a@b<.38*na*nb) and
                np.linalg.norm(p[2]-p[1])>=np.linalg.norm(p[1]-p[0])*.25)


def windows(frames):
    """Group adjacent arcs unless a measured change in velocity splits them."""
    for lo,hi in shots(frames,True):
        hot=[t for t in range(lo,hi) if height(frames[t])>.32 or frames[t].get("air_projection")]
        if not hot:continue
        groups=[]
        for t in hot:
            if not groups or t-groups[-1][-1]>5:groups.append([])
            groups[-1].append(t)
        for group in groups:
            start,end=group[0],group[-1]
            if end-start<4:continue
            release=None
            for t in range(max(start-4,lo+4),min(end-3,start+12)):
                centre=still(frames,t)
                if (centre is not None and math.dist(centre,xy(frames[t]["ball"]))<2
                        and math.dist(centre,xy(frames[t+2]["ball"]))>3.2 and
                        math.dist(centre,xy(frames[t+4]["ball"]))>7.5):
                    release=t
            if release is not None:
                start=release
            for t in range(start+5,end):
                if t-start>=5 and turn(frames,t,lo,hi):
                    if t-start<=35:yield start,t
                    start=t+1
            if 5<=end-start<=35:yield start,end


def interp(cams,k):
    t,r=divmod(k,5)
    if not r and t in cams:return cams[t],True
    left=next((i for i in range(t,t-5,-1) if i in cams),None)
    right=next((i for i in range(t+1,t+6) if i in cams),None)
    if left is None or right is None or right-left>5:return None,False
    a,b=cams[left],cams[right]
    if (np.linalg.norm(a.xy-b.xy)>5*(right-left)
            or abs(a.scale-b.scale)>.009*(right-left)):return None,False
    u=(k/5-left)/(right-left)
    result=Pose((1-u)*a.xy+u*b.xy,(1-u)*a.scale+u*b.scale,a.lens,a.ratio,max(a.sigma,b.sigma))
    return result,right-left==1


def occluded(rows,t,x,y):
    """Boots and white socks often score above the ball during a long kick.

    An image peak overlapping a body is ambiguous in a flight fit. The same
    observation is retained for contact detection, where proximity matters.
    """
    for i in ((t,) if not t%2 else (t-1,t+1)):
        if not 0<=i<len(rows) or not rows[i]:continue
        for u,v,h,q,*_ in rows[i][3] or ():
            if q>=.58 and h>10 and abs(x-u)<.42*h+2 and -.99*h<y-v<.22*h:
                return True
    return False


def collect(frames,rows,model,a,b):
    if not 0<=a<b<len(frames) or 5*b+2>=len(rows):return
    if (a and frames[a-1].get("flight3d",{}).get("samples")
            or any(f.get("contact_motion") or f.get("ball_route") or f.get("review_phase")
                   or f.get("flight3d",{}).get("samples") or f.get("stop")
                   or f.get("goal_region") for f in frames[a:b+1])):return
    cams={t:camera(frames[t],model) for t in range(a,b+1) if frames[t].get("camera_pose")}
    pixels=[]
    for j in range((b-a)*5+1):
        cam,stable=interp(cams,j+5*a)
        if cam is None:continue
        points=[]
        for x,y,q in rows[5*a+j+2][1]:
            if q<.55 or not (48<x<912 and 18<y<513):continue
            if 384<=x<=576 and y>=414 or y<69 and not 243<x<687:continue
            if occluded(rows,5*a+j+2,x,y):continue
            points.append([x,y,q])
        if points:
            cfg=[*cam.xy.round(6).tolist(),round(cam.scale,8)]
            pixels.append([j,cfg,stable,points[:5]])
    if len(pixels)<14:return
    return dict(first=a,last=b,lens=model["lens"],ratio=model["ratio"],pixels=pixels)


def baseline(frames,a,b):
    points=np.array([[*xy(f["ball"]),height(f)] for f in frames[a:b+1]])
    n=5*(b-a)
    dense=np.array([np.interp(np.arange(n+1),np.arange(len(points))*5,p) for p in points.T]).T
    for i,f in enumerate(frames[a:b]):
        for k,pos in f.get("motion30",()):
            if k==22:dense[i*5+1:i*5+5,:2]=(np.asarray(pos)-ORIGIN)*METRES
    return dense


def basis(u):
    u=np.asarray(u)
    return np.stack((1-u,u,4*u*(1-u)),axis=-1)


def solve_linear(design,target,weights):
    w=np.sqrt(np.maximum(weights,1e-10))
    return np.linalg.lstsq(design*w[:,None],target*(w[:,None] if target.ndim==2 else w),rcond=None)[0]


def prior(frames,a,b):
    n=b-a
    positions=[]
    for t in range(a,b+1):
        q=observed(frames[t])
        if q is not None:positions.append((t-a,*q))
    stationary=still(frames,a)
    if stationary is not None:
        positions=[[0,*stationary]]+[p for p in positions if p[0]]
    if len(positions)<4:return
    pos=np.array(positions)
    if pos[-1,0]-pos[0,0]<.55*n:return
    if np.linalg.norm(pos[-1,1:]-pos[0,1:])<5:return
    u=pos[:,0]/n
    design=basis(u)
    A=np.vstack([design,[0,0,1]])
    B=np.vstack([pos[:,1:],[0,0]])
    weights=np.ones(len(B))
    weights[-1]=.055
    if stationary is not None:weights[0]=6.
    for _ in range(4):
        fit=solve_linear(A,B,weights)
        residual=np.linalg.norm(design@fit-pos[:,1:],axis=1)
        weights[:-1]=np.minimum(1,1/np.maximum(residual,.1))
        if stationary is not None:weights[0]=6.
    if np.median(residual)>1.65 or np.max(residual)>3.6:return
    travel=np.linalg.norm(fit[0]-fit[1])
    if travel>5.85*n or np.linalg.norm(fit[2])>max(3.,.24*travel):return
    return fit,pos,stationary

def rays(proof):
    a,b=proof["first"],proof["last"]
    n=(b-a)*5
    output=[]
    for j,c,stable,candidates in proof["pixels"]:
        if not (0<=j<=n and .02<=c[2]<=.18 and type(stable)==bool):
            raise ValueError("invalid flight observation")
        cam=Pose(np.asarray(c[:2]),c[2],proof["lens"],proof["ratio"],1.)
        for x,y,q in candidates:
            if not (0<x<960 and 0<y<540 and .55<=q<=1.):raise ValueError("bad ball pixel")
            g=cam.ground([x,y])
            d=(cam.centre[:2]-g)/cam.centre[2]
            output.append([j,x,y,q,stable,*g,*d,*c])
    return np.asarray(output,float)


def pixels_for(world,data,lens,ratio):
    """Vectorized projection in a calibrated frame for each source observation."""
    scale=data[:,11]
    centre=data[:,9:11]
    sin=ratio*METRES[0]/METRES[1]
    cos=np.sqrt(1-sin*sin)
    depth=scale*METRES[0]*cos/(lens*sin)
    origin=centre.copy()
    origin[:,1]+=depth*cos
    g=origin+(world[:,:2]-origin)/(1-world[:,2:3]/(depth*sin)[:,None])
    v=(g-centre)*[1.,ratio]/(scale[:,None]*METRES)
    return np.array([480.,270.])+v/(1.-lens*v[:,1:])


def select(data,cost,limit):
    ok=np.flatnonzero(cost<limit)
    if not ok.size:return ok
    order=ok[np.argsort(cost[ok],kind="stable")]
    return order[np.unique(data[order,0],return_index=True)[1]]


def seeds(frames,a,b,initial,train,B):
    """Candidate parabolas come from moving camera rays and a range of arc curvatures."""
    xy0,positions,stationary=initial
    r=B@xy0-train[:,5:7]
    h=np.sum(r*train[:,7:9],axis=1)/np.maximum(.05,(train[:,7:9]**2).sum(axis=1))
    e=np.linalg.norm(r-train[:,7:9]*h[:,None],axis=1)
    choose=(e<2.1)&(h>-.85)&(h<19.)&(train[:,3]>.65)
    t2=((b-a)/6)**2
    candidates=[]
    heights=np.array([height(f) for f in frames[a:b+1]])
    if np.max(heights)>1:
        target=np.linalg.lstsq(basis(np.arange(len(heights))/(b-a)),heights,rcond=None)[0]
        if stationary is not None:target[0]=0
        candidates.append(target)
    # A release at rest is a ground constraint. The opposite endpoint can be
    # a header, an interception in flight or an unobserved continuation.
    for acceleration in (5.,8.5,12.,18.,26.):
        for end in (0.,2.2):
            candidates.append(np.array([0. if stationary is not None else .6,end,acceleration*t2/8]))
    if choose.sum()>=5:
        idx=np.flatnonzero(choose)
        w=train[idx,3]
        for _ in range(4):
            seed=solve_linear(B[idx],h[idx],w)
            err=np.abs(B[idx]@seed-h[idx])
            w=train[idx,3]*np.minimum(1,.75/np.maximum(err,.05))
        candidates.append(seed)
    scores=[]
    for z in candidates:
        if np.max(B@z)>22 or np.min(B@z)<-2:continue
        loss=np.linalg.norm(r-train[:,7:9]*(B@z)[:,None],axis=1)
        idx=select(train,loss+1.4*(1-train[:,3]),2.65)
        if len(idx)<5:continue
        score=float(np.sum((2.65-loss[idx])*train[idx,3]))
        scores.append((score,z))
    return [v for _,v in sorted(scores,key=lambda a:-a[0])[:4]]


def refine(proof,train,B,initial,start):
    """Robust joint fit of horizontal path and height with free game-time gravity."""
    xy0,positions,stationary=initial
    n=proof["last"]-proof["first"]
    coef=np.column_stack([xy0,start]).T.reshape(9)
    obs=basis(positions[:,0]/n)
    zeros=np.zeros_like(obs)
    reference=np.vstack([np.c_[obs,zeros,zeros],np.c_[zeros,obs,zeros]])
    target=positions[:,1:].T.ravel()
    weight=np.full(len(target),2.)
    if stationary is not None:weight[0]=weight[len(positions)]=9.
    # Soft regularization of horizontal curvature, not a prescribed gravity.
    reg=np.eye(9)[[2,5,6,7,8]]
    reference=np.vstack([reference,reg])
    target=np.r_[target,0.,0.,0. if stationary is not None else start[0],start[1],start[2]]
    weight=np.r_[weight,.03,.03,24. if stationary is not None else .13,.13,.025]
    g=train[:,5:7]
    d=train[:,7:9]
    Z=np.zeros_like(B)
    A=np.stack([np.c_[B,Z,-d[:,0:1]*B],np.c_[Z,B,-d[:,1:2]*B]],axis=1)
    for step in range(7):
        error=np.linalg.norm(A@coef-g,axis=1)
        cost=error+1.2*(1-train[:,3])
        idx=select(train,cost,3.8 if step<2 else 2.45 if step<5 else 1.8)
        if len(idx)<7:return
        w=train[idx,3]**2*(.32+.68*train[idx,4])*np.minimum(1.,.55/np.maximum(.1,error[idx]))
        coef=solve_linear(np.vstack([reference,A[idx].reshape(-1,9)]),
                          np.r_[target,g[idx].ravel()],np.r_[weight,np.repeat(w,2)])
    if not np.isfinite(coef).all():return
    times=train[idx,0]/(5*n)
    if (len(idx)<max(7,.60*n) or times.min()>.36 or times.max()<.64
            or sum(times<.5)<3 or sum(times>.5)<3):return
    gravity=8*coef[-1]/(n/6)**2
    if not 1.5<gravity<34:return
    dense=basis(np.arange(5*n+1)/(5*n))@coef.reshape(3,3).T
    if np.max(dense[:,2])>19.5 or np.max(dense[:,2])<1.1 or np.min(dense[:,2])<-.65:return
    if (np.max(dense[:,:2]-[107.,70.])>0 or np.min(dense[:,:2])<-2.):return
    dense[:,2]=np.maximum(0,dense[:,2])
    if stationary is not None:
        dense[0,:2]=stationary
        dense[0,2]=0.
    radar=np.linalg.norm(dense[positions[:,0].astype(int)*5,:2]-positions[:,1:],axis=1)
    if np.max(radar)>2.7 or np.median(radar)>1.05:return
    if np.linalg.norm(np.diff(dense,axis=0),axis=1).max()>1.46:return
    residual=np.linalg.norm((A@coef)[idx]-g[idx],axis=1)
    merit=float(np.sum((2.-np.minimum(2.,residual))*train[idx,3])-.85*radar.sum())
    return merit,dense,gravity,len(idx)

def evaluate(proof,data,dense):
    # The candidate set and confidence cut are fixed before ranking paths.
    pred=pixels_for(dense[data[:,0].astype(int)],data,proof["lens"],proof["ratio"])
    residual=np.linalg.norm(pred-data[:,1:3],axis=1)
    best=select(data,residual,1e5)
    err=residual[best]
    return [int((err<=14).sum()),len(err),round(float(np.mean(np.minimum(46,err))),4)]


def solve(frames,proof,diagnostic=None):
    a,b=proof["first"],proof["last"]
    if (not 0<=a<b<len(frames) or not 5<=b-a<=35 or
            any(not f["live"] or f.get("stop") or f.get("review_phase")
                or (i>a and f["cut"]) for i,f in enumerate(frames[a:b+1],a))):
        raise ValueError("unbound flight segment")
    initial=prior(frames,a,b)
    if initial is None:return
    data=rays(proof)
    training=np.isin(data[:,0]%5,(0,2,4))
    train=data[training]
    test=data[~training&(data[:,3]>=.72)&(data[:,4]>0)]
    if not len(train) or len(np.unique(test[:,0]))<6:return
    B=basis(train[:,0]/(5*(b-a)))
    candidates=[result for z in seeds(frames,a,b,initial,train,B)
                if (result:=refine(proof,train,B,initial,z)) is not None]
    if not candidates:return
    candidates.sort(key=lambda v:-v[0])
    merit,dense,g,count=candidates[0]
    # Near-tied explanations with substantially different heights are unidentifiable.
    for score,path,_,_ in candidates[1:]:
        if score>.92*merit and np.max(np.abs(path[:,2]-dense[:,2]))>1.6:return
    old=baseline(frames,a,b)
    ground=dense.copy()
    ground[:,2]=0
    before=evaluate(proof,test,old)
    after=evaluate(proof,test,dense)
    flat=evaluate(proof,test,ground)
    if diagnostic is not None:
        diagnostic.append([a,b,before,after,flat,round(g,2),round(float(max(dense[:,2])),2)])
    if (after[0]<max(5,.37*after[1]) or after[0]<before[0]
            or before[2]-after[2]<max(.9,.095*before[2])
            or after[2]>flat[2]-.65):return
    if after[0]==before[0] and before[2]-after[2]<2:return
    if (a and frames[a-1]["live"] and not frames[a]["cut"] and
            math.dist(xy(frames[a-1]["ball"]),dense[0,:2])>7.35):return
    if (b+1<len(frames) and frames[b+1]["live"] and not frames[b+1]["cut"] and
            math.dist(xy(frames[b+1]["ball"]),dense[-1,:2])>7.35):return
    encoded=dense.copy()
    encoded[:,:2]=encoded[:,:2]/METRES+ORIGIN
    return dict(xyz=encoded.round(4).tolist(),gravity=round(float(g),4),
                train=count,before=before,after=after,flat=flat,
                anchors=(initial[1][:,0].astype(int)+a).tolist())


def grounded(frames,a):
    """Reject spurious pre-kick height only with a stationary direct footprint."""
    centre=still(frames,a)
    if centre is None:return []
    out=[]
    for t in range(a-1,max(-1,a-13),-1):
        f=frames[t]
        if (not f["live"] or frames[t+1]["cut"] or f.get("stop") or
                f["ball"][2] not in (1,4) or math.dist(xy(f["ball"]),centre)>1.9 or
                f.get("flight3d",{}).get("samples")):break
        if not f.get("flight3d"):break
        out.append(t)
    return out


def apply(frames,proof,result):
    a,b=proof["first"],proof["last"]
    head=grounded(frames,a)
    first=min([a,*head])
    if a and not frames[a]["cut"] and frames[a-1]["live"] and any(j==22 for j,_ in frames[a-1].get("motion30",())):
        first=min(first,a-1)
    for t in range(first,b+1):
        f=frames[t].copy()
        if "air_prior" in f:raise ValueError("overlapping flight segments")
        f["air_prior"]={k:f[k] for k in ("ball","flight3d","motion30") if k in f}
        if t==a:
            f["air_proof"]=proof
            f["air_validation"]={k:v for k,v in result.items() if k!="xyz"}
        if t<a:f.pop("flight3d",None)
        else:
            j=5*(t-a)
            x,y,z=result["xyz"][j]
            f["ball"]=[x,y,6]
            f["flight3d"]=dict(z=z,gravity=result["gravity"],anchors=result["anchors"],dense_fit=[a,b])
            if t<b:f["flight3d"]["samples"]=result["xyz"][j+1:j+5]
        if f.get("motion30"):f["motion30"]=[r for r in f["motion30"] if r[0]!=22]
        frames[t]=f
    return len(head)


def recover(frames,rows,model,diagnostic=None):
    stats=Counter()
    for a,b in list(windows(frames)):
        if (any("air_prior" in f for f in frames[max(0,a-1):b+1]) or
                any("air_prior" in frames[t] for t in grounded(frames,a)) or
                any(f.get("reset_link") or f.get("route_prior") for f in frames[a:b+2])):continue
        stats["checked"]+=1
        proof=collect(frames,rows,model,a,b)
        if proof is None:continue
        stats["with_rays"]+=1
        result=solve(frames,proof,diagnostic)
        if result is None:continue
        stats["grounded"]+=apply(frames,proof,result)
        stats.update(accepted=1,ticks=b-a+1,samples=result["after"][1],
                     matched_before=result["before"][0],matched_after=result["after"][0])
    return stats


def restore_and_check(frames):
    if not any("air_prior" in f or "air_proof" in f for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "air_proof" in f:
            if f["air_proof"]["first"]!=t:raise ValueError("unbound flight")
            proofs.append(f["air_proof"])
        if "air_prior" in f:
            f=f.copy()
            prior=f.pop("air_prior")
            for k in ("motion30","flight3d","ball","air_proof","air_validation"):f.pop(k,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        result=solve(replay,proof)
        if not result:raise ValueError("flight evidence does not reproduce")
        apply(replay,proof,result)
    if replay!=frames:raise ValueError("3D path was changed")
    return base
