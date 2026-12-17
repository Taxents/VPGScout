"""Ball flight from a recognised release on a touchline.

The camera supplies rays. An early mini-map return constrains the ground
component of the launch, but cannot by itself determine height. Fit the
source frames before declaring an aerial delivery. Reserve two offsets of
each group of five for a projection test. A collision ends the fit.
"""
from collections import defaultdict
import math
import numpy as np
from .recovery_air import interp, rays, evaluate, select, solve_linear, baseline
from .recovery_routes import camera
from .scouting_actions import xy
from .state_geometry import ORIGIN, METRES


def collect(fs,rows,model,peaks,start,end):
    if not 0<=start<end<len(fs) or 5*end+2>=len(rows):return
    cams={t:camera(fs[t],model) for t in range(start,end+1)
          if fs[t]["live"] and fs[t].get("camera_pose") and fs[t]["camera_pose"][3]<2.1}
    pixels=[]
    ground=[]
    for j in range((end-start)*5+1):
        m,ok=interp(cams,j+5*start)
        if not m or not ok:continue
        row=[p[:3] for p in rows[5*start+j+2][1] if p[2]>=.55 and 32<p[0]<928 and 40<p[1]<514]
        if not row:continue
        pixels.append([j,[*m.xy.round(6).tolist(),round(m.scale,8)],True,row[:5]])
    if peaks is not None:
        # A player and the ball frequently occupy the same HUD cell at a
        # corner. Defer that conflict until camera rays can distinguish them.
        # A duplicate in the two readers is still just one observation.
        streams=peaks if isinstance(peaks,tuple) else (peaks,)
        for t in range(start,end+1):
            unique={}
            for stream in streams:
                if t>=len(stream):continue
                for x,y,_,_,q,*_ in stream[t]:
                    if q>=155:unique[x,y]=max(int(q),unique.get((x,y),0))
            for (x,y),q in unique.items():ground.append([t-start,*xy((x,y)),q])
    return dict(first=start,last=end,lens=model["lens"],ratio=model["ratio"],pixels=pixels,radar=ground)


def departures(proof,origin,*,height=0.):
    """Three moving points with a compatible release near the waiting body."""
    if not proof.get("pixels"):return
    data=rays(proof)
    hits=defaultdict(list)
    for p in data:
        if p[0]%5 or p[3]<.67:continue
        if 388<p[1]<572 and p[2]>=415 and height<.1:continue
        g=p[5:7]+p[7:9]*height
        hits[int(p[0]//5)+proof["first"]].append(g)
    for t,points in hits.items():
        for q in points:
            if not (1.3<math.dist(origin,q)<9.7 and q[1]<origin[1]-.65):continue
            for r in hits.get(t+1,()):
                if not 1.35<math.dist(q,r)<11 or q[1]-r[1]<.7:continue
                for s in hits.get(t+2,()):
                    if not (1.35<math.dist(r,s)<10.3 and r[1]-s[1]>.55 and
                            np.linalg.norm(s-2*r+q)<3.15):continue
                    delta=r-q
                    u=np.clip(np.dot(q-origin,delta)/(delta@delta),.1,1.4)
                    if np.linalg.norm(np.asarray(origin)+u*delta-q)>2.35:continue
                    yield t-1,np.asarray([q,r,s]),float(u)
                    break


def sample_basis(u):
    return np.column_stack((u,4*u*(1-u)))


def launch_path(obs,radar,origin,initial,length,shift,*,gravity=9.81,z0=0.):
    """Solve for end position and independent along, across and vertical curvature.

    A source-time release can fall between 6 Hz samples. Use a fractional
    offset at launch. Never force the receiving player or landing position.
    """
    duration=(5*length-shift)/30.
    times=(obs[:,0]-shift)/(5*length-shift)
    B=sample_basis(times)
    g=obs[:,5:7]+obs[:,7:9]*z0-origin
    a,b=obs[:,7:8],obs[:,8:9]
    Z=B*0.
    A=np.stack((np.c_[B,Z,-a*B],np.c_[Z,B,-b*B]),axis=1)
    vel=(initial[2]-initial[0])*.5
    scale=np.linalg.norm(vel)
    if not 1.2<scale<10.5:return
    end=(initial[1]-origin)*(length-shift/5)/(2.-shift/5)
    end=end*np.array([1.,.72])
    chord=np.linalg.norm(end)
    normal=vel/scale
    ref=np.eye(6)
    target=np.array([end[0],0.,end[1],0.,1.4-z0,gravity*duration**2/8])
    ref[[1,3]]=np.array([normal,[-normal[1],normal[0]]])@ref[[1,3]]
    target[1]=.055*chord
    weights=np.array([.008,.30,.007,.32,.38,.95])
    coef=solve_linear(ref,target,weights)
    # First fit a small neighbourhood of the departure, then extend the
    # fitted path. Only one pixel and at most one HUD point per instant.
    for i in range(10):
        errors=np.linalg.norm(A@coef-g,axis=1)
        loss=errors+1.24*(1-obs[:,3])
        ids=select(obs,loss,6 if i<2 else 3.45 if i<5 else 1.95)
        if len(ids)<5:return
        weight=obs[ids,3]**2*np.minimum(1.,.72/np.maximum(.05,errors[ids]))
        base=ref
        vals=target
        prior=weights
        steps=[]
        if len(radar):
            raw=(radar[:,0]*5-shift)/(5*length-shift)
            R=sample_basis(raw)
            error=np.linalg.norm(R@coef[:4].reshape(2,2).T+origin-radar[:,1:3],axis=1)
            use=select(radar,error+(255-radar[:,3])*.007,4.7 if i<5 else 2.85)
            if len(use):
                steps=radar[use,0].astype(int).tolist()
                z=R[use]*0.
                base=np.vstack([ref,np.c_[R[use],z,z],np.c_[z,R[use],z]])
                vals=np.r_[target,(radar[use,1:3]-origin).T.ravel()]
                rw=(radar[use,3]/240)**2*2.35
                prior=np.r_[weights,rw,rw]
        coef=solve_linear(np.vstack([base,A[ids].reshape(-1,6)]),np.r_[vals,g[ids].ravel()],
                          np.r_[prior,np.repeat(weight,2)])
    u=times[ids]
    if (len(ids)<max(8,1.60*length) or u.min()>.31 or u.max()<.84 or
            min(sum(u<.5),sum(u>=.5))<4 or np.max(np.diff(u))>.34):return
    curve=sample_basis(np.clip((np.arange(5*length+1)-shift)/(5*length-shift),0,1))
    path=curve@coef.reshape(3,2).T+[*origin,z0]
    acc=8*coef[-1]/duration**2
    if (not np.isfinite(path).all() or not 1.8<acc<23 or path[-1,2]<-.4 or
            max(path[:,2])>11 or np.linalg.norm(path[-1,:2]-origin)<8. or
            np.max(np.linalg.norm(np.diff(path,axis=0),axis=1))>1.466 or
            path[:,:2].min()<-1. or (path[:,:2]-[106,69]).max()>0.):return
    if steps:
        error=[min(math.dist(path[k*5,:2],p[1:3]) for p in radar if int(p[0])==k) for k in steps]
        if np.median(error)>1.85 or max(error)>2.9:return
    if len(steps)<2:return
    path[:,2]=np.maximum(path[:,2],0.)
    loss=np.linalg.norm((A@coef-g)[ids],axis=1)
    if np.median(loss)>.8:return
    score=float(np.sum((1.85-np.minimum(loss,1.85))*obs[ids,3])-abs(acc-gravity)*.17+1.5*len(steps))
    return score,path,round(float(acc),3),steps,len(ids)


def smooth_residual(path,train,radar,knot=None):
    """Correct slow angular drift without biasing the estimated height.

    Wide-angle registration and curl can leave coherent residuals along
    the flight. Bound the correction at the HUD anchors and endpoints.
    No held-out frame participates in this adjustment.
    """
    count=len(path)
    train=train[(train[:,0]>0)&(train[:,0]<count)]
    if not len(train):return path
    t=train[:,0].astype(int)
    xy0=train[:,5:7]+train[:,7:9]*path[t,2:3]
    target=xy0-path[t,:2]
    clocks=np.arange(count)
    fixed=[0,count-1]+([] if knot is None else [knot])
    pivots=np.arange(3,count-2,7)
    basis=np.exp(-.5*((clocks[:,None]-pivots)/6.)**2)
    reference=basis[fixed]
    if len(radar):
        indexes=(radar[:,0]*5).astype(int)
        mask=(indexes>=0)&(indexes<count)
        ref=indexes[mask]
        if len(ref):
            ids=ref[np.linalg.norm(path[ref,:2]-radar[mask,1:3],axis=1)<2.8]
            reference=np.vstack((reference,.35*basis[ids]))
    change=np.zeros((count,2))
    for j in range(4):
        err=np.linalg.norm(target-change[t],axis=1)
        ids=select(train,err+1.1*(1-train[:,3]),2.35 if not j else 1.5)
        if len(ids)<9:return path
        X=basis[t[ids]]
        weights=train[ids,3]**2*np.minimum(1.,.55/np.maximum(.05,err[ids]))
        H=X.T*weights
        A=H@X+np.eye(len(pivots))*.36+7*reference.T@reference
        change=basis@np.linalg.solve(A,H@target[ids])
    change[0]=0
    change[-1]=0
    if np.max(np.linalg.norm(change,axis=1))>1.55:return path
    result=path.copy()
    result[:,:2]+=change
    if (np.max(np.linalg.norm(np.diff(result,axis=0),axis=1))>1.466
            or result[:,:2].min()<-1. or (result[:,:2]-[106,69]).max()>0.):return path
    return result


def fit(fs,proof,t,start,points,phase,z0=0.):
    if not proof["pixels"]:return
    data=rays(proof)
    data[:,0]-=5*(t-proof["first"])
    raw=np.asarray(proof["radar"],float)
    if not len(raw):return
    raw[:,0]-=t-proof["first"]
    if (np.max(raw[:,0])<2 or np.min(raw[:,0])>7):return
    raw=raw[(raw[:,0]>0)&(raw[:,0]<=13)]
    if not len(raw):return
    start=np.asarray(start)
    first=max(-.5,round((1-phase)*5,1))
    candidates=[]
    for n in range(5,min(proof["last"]-t,13)+1):
        end=t+n
        ticks=fs[t:end+1]
        if any(not f["live"] or j and f["cut"] or f.get("flight3d") or f.get("contact_motion")
               or f.get("reset_flow") or f.get("stop") for j,f in enumerate(ticks)):break
        train=data[(data[:,0]>0)&(data[:,0]<=5*n)&np.isin(data[:,0]%5,(0,2,4))]
        test=data[(data[:,0]>0)&(data[:,0]<5*n)&np.isin(data[:,0]%5,(1,3))&(data[:,3]>=.7)]
        if len(train)<9 or len(np.unique(test[:,0]))<max(5,n):continue
        radar=raw[raw[:,0]<=n]
        if len(radar)<2:continue
        attempts=[]
        for shift in sorted({max(0.,min(4.5,first+step)) for step in (0,-1.,1.)}):
            result=launch_path(train,radar,start,points,n,shift,z0=z0)
            if result:attempts.append(result)
        if not attempts:continue
        score,path,g,steps,size=max(attempts,key=lambda r:r[0])
        if max(path[:,2])<1.25:continue
        if any(r[0]>.93*score and np.max(np.abs(r[1][:,2]-path[:,2]))>1.5 for r in attempts):continue
        if end+1<len(fs) and fs[end+1]["live"] and not fs[end+1]["cut"]:
            if math.dist(xy(fs[end+1]["ball"]),path[-1,:2])>7.3:continue
        if end+1<len(fs) and fs[end+1].get("flight3d"):
            if abs(fs[end+1]["flight3d"]["z"]-path[-1,2])>2.2:continue
        elif path[-1,2]>3.1:continue
        # Select the end by training support and motion alone. A path
        # missing its held-out check cannot try another set of endpoints.
        candidates.append((score,n,path,g,steps,size,test))
    if not candidates:return
    _,n,path,g,steps,size,test=max(candidates,key=lambda r:r[0])
    path=smooth_residual(path,data[np.isin(data[:,0]%5,(0,2,4))],raw)
    before=evaluate(proof,test,baseline(fs,t,t+n))
    flat=path.copy()
    flat[:,2]=0.
    old=evaluate(proof,test,flat)
    after=evaluate(proof,test,path)
    if after[0]<max(5,.67*after[1]) or after[2]>11.5 or after[2]>min(old[2]-6,before[2]-3.):return
    path[:,:2]=path[:,:2]/METRES+ORIGIN
    return dict(xyz=path.round(4).tolist(),first=t,last=t+n,gravity=g,
                anchors=[k+t for k in steps],training=size,before=before,flat=old,after=after)


def takeoffs(proof,origin,*,height=0.):
    for t,p,u in departures(proof,origin,height=height):
        if t>=proof["first"]:yield t,p,u


def lifts(obs,raw):
    """Late high points seed the second arc. Exclude ambiguous HUD markers."""
    if not len(raw):return
    for t,x,y,q in raw:
        if q<190 or t<7:continue
        samples=obs[(obs[:,0]==t*5)&(obs[:,3]>=.7)]
        if not len(samples):continue
        offset=[x,y]-samples[:,5:7]
        direction=samples[:,7:9]
        h=(direction*offset).sum(1)/np.maximum(.05,(direction**2).sum(1))
        err=np.linalg.norm(offset-direction*h[:,None],axis=1)
        candidates=np.flatnonzero((err<1.8)&(h>2.65)&(h<15.))
        if len(candidates)!=1:continue
        yield [t,x,y,float(h[candidates[0]])]


def reconnect(fs,t,point):
    """Re-estimate an existing interpolation after its inbound anchor moved."""
    for k in range(t+1,min(t+5,len(fs))):
        f=fs[k]
        if not f["live"] or f["cut"] or f.get("reset_flow") or f.get("contact_motion"):return
        end=xy(f["ball"])
        if math.dist(end,point)<6.85*(k-t):
            return {i:(np.asarray(point)+(np.array(end)-point)*(i-t)/(k-t)).round(4).tolist()
                    for i in range(t+1,k)}
        if f["ball"][2] not in (2,5,6) or f.get("flight3d") or f.get("review_phase"):return


def continuation(fs,t,impact,initial,obs,raw,checkpoints,end):
    """Fit the second arc against observations AFTER a candidate impact.

    The first arc supplies a common start point. Require later measured
    ground positions and actual image motion. No player action is implied.
    """
    dt=end-impact
    p0=initial[-1]
    obs=obs[(obs[:,0]>5*impact)&(obs[:,0]<=5*end)]
    if len(obs)<8:return
    radar=raw[(raw[:,0]>impact)&(raw[:,0]<=end)]
    s=np.asarray([pt for pt in checkpoints if impact+2<=pt[0]<=end+3])
    if len(s)<2 or int(max(s[:,0])-min(s[:,0]))<1:return
    v=s[:,0]-impact
    V=(s[:,1:]-p0)/v[:,None]
    V[:,2]+=.5*9.81*v/36.
    velocity=np.median(V,0)
    if np.linalg.norm(velocity)>6.45:return
    z0=p0[2]
    dz=velocity[2]*dt-9.81*dt**2/72
    zf=float(np.clip(z0+dz,.5,2.4))
    end_obs=fs[t+end+1] if t+end+1<len(fs) and fs[t+end+1]["live"] else None
    if not end_obs or end_obs["cut"]:return
    linking=end_obs.get("flight3d")
    if linking:zf=linking["z"]
    # Reject implausible endpoints before solving a candidate window.
    if not linking and abs(dz+z0-zf)>4.4:return
    if math.dist(p0[:2]+velocity[:2]*dt,xy(end_obs["ball"]))>18.:return
    tau=(obs[:,0]/5-impact)/dt
    B=sample_basis(tau)
    Z=B*0.
    A=np.stack([np.c_[B,Z,-obs[:,7:8]*B],np.c_[Z,B,-obs[:,8:9]*B]],axis=1)
    g=obs[:,5:7]+obs[:,7:9]*z0-p0[:2]
    ref=np.eye(6)
    target=np.array([velocity[0]*dt,0.,velocity[1]*dt,0.,zf-z0,9.81*dt**2/(36*8)])
    coef=target.copy()
    keep=np.array([.015,.4,.015,.4,1.8 if linking else 1.1,.7])
    for i in range(8):
        error=np.linalg.norm(A@coef-g,axis=1)
        ids=select(obs,error+1.25*(1-obs[:,3]),6. if i<2 else 3.8 if i<4 else 2.2)
        if len(ids)<5:return
        weight=obs[ids,3]**2*np.minimum(1.,.75/np.maximum(.05,error[ids]))
        base=ref
        vals=target
        prior=keep
        steps=[]
        if len(radar):
            R=sample_basis((radar[:,0]-impact)/dt)
            error2=np.linalg.norm(R@coef[:4].reshape(2,2).T+p0[:2]-radar[:,1:3],axis=1)
            use=select(radar,error2+(255-radar[:,3])*.007,5.5 if i<4 else 2.95)
            if len(use):
                steps=radar[use,0].astype(int).tolist()
                z=R[use]*0.
                base=np.vstack([ref,np.c_[R[use],z,z],np.c_[z,R[use],z]])
                vals=np.r_[target,(radar[use,1:3]-p0[:2]).T.ravel()]
                rw=(radar[use,3]/240)**2*2.7
                prior=np.r_[keep,rw,rw]
        coef=solve_linear(np.vstack([base,A[ids].reshape(-1,6)]),np.r_[vals,g[ids].ravel()],
                          np.r_[prior,np.repeat(weight,2)])
    u=tau[ids]
    if (len(ids)<max(5,1.34*dt) or u.min()>.44 or u.max()<.78 or
            min(sum(u<.5),sum(u>=.5))<2 or np.max(np.diff(u))>.38):return
    if len(steps)<2 and not linking:return
    curve=sample_basis(np.arange(5*dt+1)/(5*dt))
    path=curve@coef.reshape(3,2).T+p0
    acc=8*coef[-1]/(dt/6.)**2
    if (not np.isfinite(path).all() or not 1.6<acc<22.5 or path[-1,2]<-.35 or
            max(path[:,2])>15 or max(path[:,2])<3. or
            np.max(np.linalg.norm(np.diff(path,axis=0),axis=1))>1.457 or
            min(path[:,0])<-1. or (path[:,:2]-[106,69]).max()>0.):return
    path[:,2]=np.maximum(path[:,2],0.)
    if linking and abs(path[-1,2]-zf)>1.85:return
    if not linking and path[-1,2]>3.1:return
    if reconnect(fs,t+end,path[-1,:2]) is None:return
    loss=np.linalg.norm((A@coef-g)[ids],axis=1)
    if np.median(loss)>.85:return
    score=float(np.sum((1.85-np.minimum(loss,1.85))*obs[ids,3])-abs(acc-9.81)*.12+1.5*len(steps))
    return score,path,round(float(acc),3),steps,len(ids)


def redirect(fs,proof,t,start,points,phase):
    data=rays(proof)
    data[:,0]-=5*(t-proof["first"])
    train=data[(data[:,0]>0)&np.isin(data[:,0]%5,(0,2,4))]
    raw=np.asarray(proof["radar"],float)
    if not len(raw):return
    raw[:,0]-=t-proof["first"]
    raw=raw[(raw[:,0]>0)&(raw[:,0]<=27)]
    if len(raw)<4:return
    checkpoints=list(lifts(train,raw))
    if len(checkpoints)<2:return
    first=max(-.5,round((1-phase)*5,1))
    start=np.asarray(start)
    answers=[]
    for n in range(5,min(proof["last"]-t-3,12)+1):
        block=fs[t:t+n+1]
        if any(not f["live"] or j and f["cut"] or f.get("flight3d") or f.get("contact_motion")
               or f.get("reset_flow") or f.get("stop") for j,f in enumerate(block)):break
        hot=train[train[:,0]<=5*n]
        if len(hot)<9:continue
        radar=raw[raw[:,0]<=n]
        if len(radar)<2:continue
        attempts=[]
        for shift in sorted({max(0.,min(4.5,first+step)) for step in (0,-1.,1.)}):
            r=launch_path(hot,radar,start,points,n,shift)
            if r and .45<=r[1][-1,2]<=3.65:attempts.append(r)
        if not attempts:continue
        score,path,g,steps,size=max(attempts,key=lambda r:r[0])
        # A redirect requires a participant in reach in the image region.
        if not any(p[3] in (1,3,4) and math.dist(xy(p[1:]),path[-1,:2])<3.7
                   for f in fs[t+n-1:t+n+2] for side in ("team","other") for p in f[side]):continue
        for end in range(n+3,min(proof["last"]-t,n+19)+1):
            if any(not f["live"] or f["cut"] or f.get("flight3d") or f.get("contact_motion")
                   or f.get("reset_flow") or f.get("stop") for f in fs[t+n+1:t+end+1]):break
            result=continuation(fs,t,n,path,train,raw,checkpoints,end)
            if not result:continue
            val,path2,g2,steps2,size2=result
            diff=np.linalg.norm(path2[1]+path[-2]-2*path2[0])
            if diff<.18:continue
            dense=np.vstack((path,path2[1:]))
            merit=score+val-abs(path[-1,2]-1.9)-max(0.,diff-1.6)
            answers.append((merit,n,end,dense,g,g2,steps+steps2,size+size2))
    if not answers:return
    score,n,end,path,g,g2,steps,size=max(answers,key=lambda x:x[0])
    for v,i,j,p,*_ in answers:
        if v<score*.945:continue
        reach=min(len(p),len(path))
        if abs(n-i)>2 and np.max(np.linalg.norm(p[:reach]-path[:reach],axis=1))>3.5:return
    test=data[(data[:,0]>0)&(data[:,0]<5*end)&np.isin(data[:,0]%5,(1,3))&(data[:,3]>=.7)]
    if len(np.unique(test[:,0]))<max(9,end):return
    path=smooth_residual(path,train,raw,5*n)
    before=evaluate(proof,test,baseline(fs,t,t+end))
    flat=path.copy()
    flat[:,2]=0.
    old=evaluate(proof,test,flat)
    after=evaluate(proof,test,path)
    if after[0]<max(8,.58*after[1]) or after[2]>14 or after[2]>min(old[2]-7,before[2]-5.):return
    for part in (test[test[:,0]<n*5],test[test[:,0]>n*5]):
        if not len(part):return
        hit,total,loss=evaluate(proof,part,path)
        if hit<max(3,total*.48) or loss>18:return
    bridge=reconnect(fs,t+end,path[-1,:2])
    path[:,:2]=path[:,:2]/METRES+ORIGIN
    return dict(xyz=path.round(4).tolist(),first=t,last=t+end,gravity=g,bridge=bridge,
                redirected=t+n,second_gravity=g2,anchors=[k+t for k in steps],
                training=size,before=before,flat=old,after=after)
