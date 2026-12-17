"""Identify unlabelled flights from camera motion between plausible endpoints.

A high clearance can be detected in almost every image and still move across
the wrong side of the pitch when every ray is intersected with the grass.
Look for a coherent apparent bow towards the far touchline, fit a lifted path
with weak horizontal curvature, then compare both hypotheses on intervening
images. The endpoints and resulting heights remain explicitly uncertain.
"""
from collections import Counter
import math
import numpy as np
from .continuous_replay import shots
from .scouting_actions import xy,DIRECT,SIDES
from .recovery_air import (rays,basis,solve_linear,evaluate,select,collect,baseline,observed,height)
from .state_geometry import ORIGIN,METRES


def allowed(f):
    return not any(f.get(k) for k in ("stop","restart","goal_region","review_phase","air_prior",
                 "route_prior","kick_view","net_fit","throw_fit","contact_fit","contact_motion",
                 "reset_flow","reset_link","clearance_prior")) and not f.get("flight3d",{}).get("samples")


def windows(fs):
    for lo,hi in shots(fs,True):
        n=hi-lo
        if n<9:continue
        pos=np.asarray([xy(f["ball"]) for f in fs[lo:hi]])
        v=np.diff(pos,axis=0)
        speed=np.linalg.norm(v,axis=1)
        jerk=np.r_[0,np.linalg.norm(np.diff(v,axis=0),axis=1),0]
        bad=np.r_[0,np.cumsum([not allowed(f) for f in fs[lo:hi]])]
        air=np.r_[0,np.cumsum([height(f)>.7 for f in fs[lo:hi]])]
        foot=[]
        for i,f in enumerate(fs[lo:hi]):
            foot.append(min((math.dist(pos[i],xy(p[1:])) for k in SIDES for p in f[k] if p[3] in DIRECT),
                            default=100.))
        foot=np.asarray(foot)
        fast=np.r_[False,speed>1.72]
        end=np.r_[speed<2.1,False]|(jerk>1.45)
        start=np.r_[False,speed<2.1]|(jerk>1.45)
        usable=(foot<2.95)|np.array([observed(f) is not None for f in fs[lo:hi]])
        begins=np.flatnonzero(start&usable&np.r_[speed>1.6,False])
        finishes=np.flatnonzero(end&usable&fast)
        proposed=[]
        for a in begins.tolist():
            for b in finishes[(finishes>=a+8)&(finishes<=a+26)].tolist():
                m=b-a
                if bad[b+1]>bad[a] or air[b+1]-air[a]>m*.3:continue
                if min(foot[a],foot[b])>2.95:continue
                travel=np.linalg.norm(pos[b]-pos[a])
                if travel<16 or not 1.15<travel/m<5.55:continue
                if not 1<=a or b+1>=n:continue
                cur=pos[a:b+1]
                u=np.arange(m+1)/m
                delta=(1-u[:,None])*cur[0]+u[:,None]*cur[-1]-cur
                centre=(u>=.25)&(u<=.75)
                # A ground overlay or a single bad measurement cannot give
                # sustained multi-metre displacement for the middle of a pass.
                if (np.median(delta[centre,1])<4.2 or np.percentile(delta[centre,1],25)<2.95 or
                        np.median(np.abs(delta[centre,0]))>max(5.,travel*.16)):continue
                if sum(f["ball"][2]==4 for f in fs[lo+a+1:lo+b])<max(4,m*.4):continue
                if np.median(foot[a+2:b-1])<3.:continue
                score=float(np.median(delta[centre,1])+.8*min(m,17)
                            -min(foot[a],4)-min(foot[b],4)+min(jerk[a]+jerk[b],6))
                proposed.append((score,lo+a,lo+b))
        # A first touch or clearance can be hidden for several tenths of a
        # second. The contact is an interval. Keep the candidate tied to a
        # local take-off and landing but let the visible arc start later.
        expanded={}
        for score,a,b in proposed:
            for da,db in ((0,0),(1,0),(2,0),(0,1),(0,2),(1,1),(2,1)):
                if b-a-da-db<8:continue
                first,last=a+da,b-db
                if any(np.linalg.norm(pos[t-lo]-pos[s-lo])>4.5*abs(t-s)
                       for t,s in ((first,a),(last,b)) if t!=s):continue
                merit=score-.4*(da+db)
                expanded[first,last]=max(merit,expanded.get((first,last),-100.))
        yield from sorted(((v,a,b) for (a,b),v in expanded.items()),reverse=True)


def radar_row(fs,a,b):
    return [(t-a,*q) for t in range(a,b+1) if (q:=observed(fs[t])) is not None]


def fit(proof,train,ends,radar):
    a,b=proof["first"],proof["last"]
    n=b-a
    u=train[:,0]/(5*n)
    B=basis(u)
    g=train[:,5:7]
    d=train[:,7:9]
    Z=np.zeros_like(B)
    A=np.stack([np.c_[B,Z,-d[:,0:1]*B],np.c_[Z,B,-d[:,1:2]*B]],axis=1)
    # Decompose curvature along and across the expected direction of travel.
    chord=ends[1]-ends[0]
    travel=np.linalg.norm(chord)
    if travel<15:return
    along=chord/travel
    normal=np.array([-along[1],along[0]])
    ref=np.eye(9)[[0,1,3,4,6,7,8,2,5]]
    ref[7:]=np.column_stack([along,normal]).T@ref[7:]
    prior_g=8.3*(n/6)**2/8
    target=np.r_[ends.T.ravel(),.35,.45,prior_g,.05*travel,0.]
    weights=np.array([5.,5.,5.,5.,4.,4.,.23,.38,1.8])
    if radar:
        obs=basis(np.asarray(radar)[:,0]/n)
        ref=np.vstack((ref,np.c_[obs,np.zeros((len(obs),6))],
                      np.c_[np.zeros_like(obs),obs,np.zeros_like(obs)]))
        target=np.r_[target,np.asarray(radar)[:,1:].T.ravel()]
        weights=np.r_[weights,np.full(len(radar)*2,2.4)]
    coef=solve_linear(ref,target,weights)
    for it in range(8):
        error=np.linalg.norm(A@coef-g,axis=1)
        idx=select(train,error+1.25*(1-train[:,3]),5.5 if it<2 else 3.2 if it<4 else 1.95)
        if len(idx)<9:return
        w=train[idx,3]**2*(.35+.65*train[idx,4])*np.minimum(1.,.75/np.maximum(.1,error[idx]))
        coef=solve_linear(np.vstack([ref,A[idx].reshape(-1,9)]),
                          np.r_[target,g[idx].ravel()],np.r_[weights,np.repeat(w,2)])
    T=u[idx]
    count=len(idx)
    if (count<max(10,1.05*n) or np.min(T)>.28 or np.max(T)<.72 or
            min(sum(T<.4),sum(T>.6),sum((T>=.35)&(T<=.65)))<3):return
    dense=basis(np.arange(5*n+1)/(5*n))@coef.reshape(3,3).T
    if not np.isfinite(dense).all():return
    gravity=8*coef[-1]/(n/6)**2
    acc_along=coef[[2,5]]@along
    acc_across=coef[[2,5]]@normal
    if (not 4.1<=gravity<=14.9 or not -1.5<acc_along<travel*.2 or abs(acc_across)>2.
            or max(abs(coef[6]),abs(coef[7]))>2. or min(coef[6],coef[7])<-.88
            or not 1.85<np.max(dense[:,2])<19.3
            or np.max(np.linalg.norm(dense[[0,-1],:2]-ends,axis=1))>1.65
            or np.min(dense[:,:2])<-1. or np.max(dense[:,:2]-[106.,69.])>0.):return
    dense[:,2]=np.maximum(dense[:,2],0.)
    speed=np.linalg.norm(np.diff(dense,axis=0),axis=1)
    if speed.max()>1.4:return
    if radar:
        err=[np.linalg.norm(dense[t*5,:2]-[x,y]) for t,x,y in radar]
        if max(err)>2.6 or np.median(err)>1.65:return
    return dense,float(gravity),count,round(float(acc_across),4)


def solve(fs,proof):
    a,b=proof["first"],proof["last"]
    if (not 0<a<b<len(fs)-1 or not 8<=b-a<=26 or not fs[a-1]["live"] or not fs[b+1]["live"]
            or any(not allowed(f) or not f["live"] or f.get("cut") for f in fs[a:b+1])):
        raise ValueError("unbound lifted path")
    data=rays(proof)
    training=np.isin(data[:,0]%5,(0,2,4))
    train=data[training]
    test=data[~training&(data[:,3]>=.7)&(data[:,4]>0)]
    if not len(train) or len(np.unique(test[:,0]))<max(7,b-a-3):return
    ends=np.array([xy(fs[t]["ball"]) for t in (a,b)])
    radar=radar_row(fs,a,b)
    result=fit(proof,train,ends,radar)
    if not result:return
    dense,g,count,curvature=result
    if (math.dist(xy(fs[a-1]["ball"]),dense[0,:2])>7.35 or
            math.dist(xy(fs[b+1]["ball"]),dense[-1,:2])>7.35):return
    before=baseline(fs,a,b)
    ground=dense.copy()
    ground[:,2]=0.
    prior=evaluate(proof,test,before)
    after=evaluate(proof,test,dense)
    flat=evaluate(proof,test,ground)
    if (after[0]<max(7,after[1]*.72,prior[0]-1) or after[2]>min(10.,prior[2]+2.5)
            or after[2]>flat[2]-8 or flat[0]>.58*after[1]):return
    dense[:,:2]=dense[:,:2]/METRES+ORIGIN
    return dict(xyz=dense.round(4).tolist(),before=prior,after=after,flat=flat,train=count,
                gravity=round(g,4),curvature=curvature,anchors=[t+a for t,*_ in radar],
                endpoints=[a,b],source="camera_arc")


def apply(frames,proof,result):
    a,b=proof["first"],proof["last"]
    for t in range(a-1,b+1):
        f=frames[t].copy()
        if "clearance_prior" in f:raise ValueError("overlapping unlabelled flights")
        f["clearance_prior"]={k:f[k] for k in ("ball","motion30","flight3d") if k in f}
        if t==a:
            f["clearance_proof"]=proof
            f["clearance_check"]={k:v for k,v in result.items() if k!="xyz"}
        if t>=a:
            j=5*(t-a)
            x,y,z=result["xyz"][j]
            f["ball"]=[x,y,6]
            f["flight3d"]=dict(z=z,gravity=result["gravity"],anchors=result["anchors"],
                               camera_arc=[a,b],uncertain=True)
            if t<b:f["flight3d"]["samples"]=result["xyz"][j+1:j+5]
        if f.get("motion30"):f["motion30"]=[r for r in f["motion30"] if r[0]!=22]
        frames[t]=f


def recover(fs,rows,model):
    stats=Counter()
    proposals=[]
    for _,a,b in windows(fs):
        if not allowed(fs[a-1]) or not allowed(fs[b+1]):continue
        proof=collect(fs,rows,model,a,b)
        if proof is None:continue
        stats["checked"]+=1
        result=solve(fs,proof)
        if result is None:continue
        err=result["after"]
        score=err[0]-.2*err[2]+.3*result["train"]-abs(result["gravity"]-8.3)*.65
        proposals.append((score,proof,result))
    for _,proof,r in sorted(proposals,key=lambda x:-x[0]):
        a,b=proof["first"],proof["last"]
        if any(f.get("clearance_prior") for f in fs[a-1:b+2]):continue
        apply(fs,proof,r)
        stats.update(accepted=1,ticks=b-a+1,samples=r["after"][1],before=r["before"][0],
                     lifted=r["after"][0],flat=r["flat"][0])
    return stats


def restore_and_check(frames):
    if not any("clearance_prior" in f or "clearance_proof" in f for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "clearance_proof" in f:
            if f["clearance_proof"]["first"]!=t:raise ValueError("unbound clearance")
            proofs.append(f["clearance_proof"])
        if "clearance_prior" in f:
            f=f.copy()
            prior=f.pop("clearance_prior")
            for k in ("ball","motion30","flight3d","clearance_proof","clearance_check"):f.pop(k,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        proposal=solve(replay,proof)
        if not proposal:raise ValueError("unsupported clearance")
        apply(replay,proof,proposal)
    if replay!=frames:raise ValueError("altered clearance")
    return base
