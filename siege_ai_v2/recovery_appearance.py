"""Select a ball appearance by agreement with the primary HUD on this feed.

A match can use a dark, multi-panel ball which the temporal white-ball
network mistakes for shoes. Validate at separated times before switching.
All of the original 30 Hz measurements remain available for comparison.
"""
from collections import Counter
import numpy as np
from .scouting_actions import xy
from .recovery_routes import camera


def anchors(data):
    for t,f in enumerate(data["frames"]):
        if (not f["live"] or not f.get("ball") or f["ball"][2]!=1
                or (f.get("flight3d") or {}).get("z",0)>.4):
            continue
        cam=camera(f,data["projection_model"])
        if cam is None or cam.sigma>1.3:continue
        point=xy(f["ball"])
        centre=cam.project([*point,.1])
        if 110<centre[0]<850 and 115<centre[1]<500:
            yield t,cam,point


def comparison(reference,peaks):
    """Measure top and any agreement separately. Wrong strong peaks cost votes."""
    stats=Counter(anchors=0,near=0,strong=0,top=0,wrong=0)
    minutes=Counter()
    for t,cam,point in reference:
        row=peaks[5*t+2]
        stats["anchors"]+=1
        if not row:continue
        pixel=np.array(row)
        errors=np.linalg.norm(cam.ground(pixel[:,:2])-point,axis=1)
        close=errors<1.9
        if np.any(close & (pixel[:,2]>=.42)):stats["near"]+=1
        if np.any(close & (pixel[:,2]>=.82)):stats["strong"]+=1
        if pixel[0,2]>=.82:
            if close[0]:
                stats["top"]+=1
                minutes[t//360]+=1
            if errors[0]>3.8:stats["wrong"]+=1
    return dict(stats,minutes=sum(n>=3 for n in minutes.values()))


def weak(stats):
    n=stats["anchors"]
    return n>=180 and stats["near"]<.15*n and stats["strong"]<.04*n


def better(old,new):
    n=old["anchors"]
    return (n==new["anchors"] and weak(old) and new["strong"]>=.30*n
            and new["top"]>=.24*n and new["top"]>=old["top"]+.15*n
            and new["minutes"]>=4 and new["wrong"]<old["wrong"])


def select(db,data,primary,signals,online):
    from . import scouting_ball_scan as scan
    from .state_capture import load
    from .source_alignment import corrected
    from .scouting_contacts import measurement_folder
    if not data.get("source_screen"):return
    ref=list(anchors(data))
    if len(ref)<180:return
    rows=corrected(load(data,measurement_folder(primary)),signals)
    if len(rows)!=5*len(data["frames"]):raise ValueError("unbound source frames")
    old=comparison(ref,[r[1] for r in rows])
    if not weak(old):return
    blocks=signals["spec"]["camera"]
    extra=scan.load(db,data,blocks)
    if extra is None:
        if not online:raise FileNotFoundError("missing ball appearance pass")
        extra=scan.collect(db,data,blocks)
    segments=boundaries(data["frames"])
    filtered=coherent(extra["rows"],segment_ids(segments,len(rows)))
    new=comparison(ref,filtered)
    decision=dict(standard=old,specialist=new,selected=better(old,new))
    print("Ball appearance",data["id"],decision,flush=True)
    decision["segments"]=segments
    signals["appearance"]=dict(extra,decision=decision)


def apply(rows,signals):
    selected=(signals or {}).get("appearance")
    if not selected or not selected["decision"]["selected"]:return rows
    other=selected["rows"]
    if len(rows)!=len(other):raise ValueError("different camera clock")
    other=coherent(other,segment_ids(selected["decision"]["segments"],len(rows)))
    # Keep one coherent score scale. Secondary observations cannot become
    # additional votes for the same pixel in the path fitter.
    return [[row[0],peaks,*row[2:]] for row,peaks in zip(rows,other,strict=True)]


def coherent(peaks,breaks):
    """Discount isolated pixel detections using both sides of the trajectory.

    No point moves and no score increases. A change of direction at a foot
    or a bounce may interrupt one side. Preserve a clear one-sided run.
    Work on the camera clock, before the pitch and height solutions.
    """
    n=len(peaks)
    if not n:return []
    if len(breaks)!=n:raise ValueError("unbound source segments")
    raw=np.zeros((n,8,3),np.float32)
    for i,row in enumerate(peaks):
        if len(row)>8:raise ValueError("too many detector peaks")
        if row:raw[i,:len(row)]=row
    if not np.isfinite(raw).all() or raw[:,:,2].min()<0 or raw[:,:,2].max()>1:
        raise ValueError("invalid ball peaks")
    samples=raw[:,:,:2]
    strength=raw[:,:,2]
    score=np.zeros_like(strength)
    count=np.zeros_like(strength)
    # A long pass or a pan can move the pixel quickly. Score a pair
    # of detections by how closely its midpoint returns to the centre.
    for k in (1,2,3):
        neighbours=[]
        for delta in (-k,k):
            shifted=np.roll(raw,-delta,axis=0)
            valid=np.roll(breaks,-delta)==breaks
            if delta<0:valid[:-delta]=False
            else:valid[-delta:]=False
            dx=shifted[:,None,:,0]-samples[:,:,None,0]
            dy=shifted[:,None,:,1]-samples[:,:,None,1]
            sq=dx*dx+dy*dy
            weighted=shifted[:,None,:,2]*np.exp(-sq/(2*(17*k)**2))
            idx=np.argmax(weighted,axis=2)
            v=np.arange(n)[:,None]
            best=shifted[v,idx]
            q=weighted.max(axis=2)*valid[:,None]
            neighbours.append((best[:,:,:2],q,valid))
        (left,q,a),(right,r,b)=neighbours
        error=np.linalg.norm(left+right-2*samples,axis=-1)
        pair=np.sqrt(q*r)*np.exp(-.5*(error/(3+1.25*k))**2)
        score+=np.maximum(.68*np.maximum(q,r),pair)
        count+=(a|b)[:,None]
    consistency=score/np.maximum(count,1)
    factor=np.clip(.24+1.05*consistency,.24,1.)
    factor[count==0]=1.
    revised=strength*factor
    out=[]
    for row,p in zip(peaks,revised,strict=True):
        result=[[x,y,round(min(q,float(v)),4)] for (x,y,q),v in zip(row,p) if v>=.25]
        out.append(sorted(result,key=lambda r:-r[2]))
    return out


def boundaries(frames):
    cut=np.asarray([bool(f.get("cut") or not f.get("live") or f.get("stop")) for f in frames])
    cut[1:]|=np.asarray([not f.get("live") or f.get("stop",False) for f in frames[:-1]])
    return np.flatnonzero(cut).tolist()


def segment_ids(points,n):
    if n%5 or any(type(t)!=int or t<0 or t*5>=n for t in points):
        raise ValueError("unbound source segments")
    cut=np.zeros(n//5,np.int32)
    cut[points]=1
    return np.repeat(np.cumsum(cut,dtype=np.int32),5)
