"""Cross-check pitch lines against motion and the available camera anchors."""
from math import hypot
import numpy as np
from .pitch_first import METRES


def difference(a,b):
    return float(np.linalg.norm((np.asarray(a[1])-b[1])*METRES)),abs(a[0]-b[0])


def step(fit,flow,direction):
    scale,origin=fit[:2]
    zoom,shift,n,e=flow
    if n<18 or e>1.6 or abs(1-zoom)>.04 or hypot(*shift)>90:return None
    if direction==1:return scale*zoom,np.asarray(origin)+scale*np.asarray(shift)
    scale=scale/zoom
    return scale,np.asarray(origin)-scale*np.asarray(shift)


def original_lines(frames):
    """Keep earlier line detections outside the windows requested for recapture.

    Only original markings (source -1) can seed a view. No prior body fit,
    gap fill or propagated camera can count as a fresh observation.
    """
    raw={}
    for t,f in enumerate(frames):
        fit=f.get("transform")
        if not f["live"] or not fit or fit[2]!=-1 or not 0<=fit[3]<=.24:continue
        scale,origin=fit[:2]
        if not (.04<=scale<=.17 and np.isfinite(origin).all()):continue
        kind="circle" if abs(origin[0]-111)<26 else "left" if origin[0]<111 else "right"
        raw[t]=(scale,np.asarray(origin),kind,1-fit[3])
    confirmed={}
    for t,f in raw.items():
        k=0
        for direction in (-1,1):
            for j in (1,2,3,4):
                u=t+j*direction
                if not 0<=u<len(frames) or not frames[u]["live"] or frames[max(u,u-direction)]["cut"]:break
                if u not in raw or raw[u][2]!=f[2]:continue
                d,z=difference(f,raw[u])
                if d<=j*1.6 and z<=j*.006:k+=1
        if k>=2:confirmed[t]=f
    return confirmed


def sensor_cuts(data,field,source_edges):
    """A later tracker reset is not necessarily a change of TV camera.

    Keep every source cut. Only continuous, well-distributed optical flow
    can reconnect spurious single-sample resets added by a previous solver.
    """
    frames=data["frames"]
    cuts={i for i,f in enumerate(frames) if f["cut"]}
    if source_edges is None or not field:return cuts,{}
    fixed={}
    for t in sorted(cuts-set(source_edges)):
        if not t or not frames[t-1]["live"] or not frames[t]["live"]:continue
        flow=field["flow"].get(t)
        if not flow or flow[2]<24 or flow[3]>1.35:continue
        if step((1,[0,0]),flow,1) is None:continue
        if not any(k in field["flow"] and field["flow"][k][2]>=18 and
                   field["flow"][k][3]<1.6 for k in (t-1,t+1)):continue
        if any(f.get("restart") or f.get("stop") for f in frames[t-1:t+1]):continue
        fixed[t]=flow
        cuts.remove(t)
    return cuts,fixed


def select(geometry,model,live,cuts):
    """Require the same physical line group over at least three source images.

    Verify the changing pose against turf motion, measured separately. Do not
    propagate a fit across a video cut, missing frame or unsupported zoom.
    """
    if not geometry:return {},{}
    lens=geometry["model"]
    if (abs(lens["ratio"]-model["ratio"])>.025 or abs(lens["lens"]-model["lens"])>.00012):
        return {},{}
    flow={k:r for k,r in geometry["flow"].items() if 0<k<len(live)
          and k not in cuts and live[k] and live[k-1]}
    lines=geometry["lines"]
    trusted=dict(geometry.get("primary_lines",{}))
    for t,(s,o,part,q) in lines.items():
        if not live[t] or q<.76 or not .72*model["scale"]<s<1.28*model["scale"]:continue
        support=0
        for direction in (-1,1):
            fit=(s,o)
            for i in (1,2,3):
                u=t+direction*i
                v=flow.get(max(u,u-direction))
                if not v:break
                fit=step(fit,v,direction)
                if fit is None:break
                if u not in lines:continue
                other=lines[u]
                if other[2]!=part or other[3]<.72:break
                d,z=difference(fit,other)
                if d>.9 or z>.005:break
                support+=1
        if support>=2:trusted[t]=(s,np.array(o),part,q)
    return trusted,flow


def verify(lines,turf,fits):
    """Use known neighbouring same-shot camera fits to veto line aliases."""
    confirmed={}
    for t,line in lines.items():
        if t in fits:continue
        contradiction=False
        for direction in (-1,1):
            current=line
            for i in range(1,13):
                k=t+direction*i
                flow=turf.get(max(k,k-direction))
                if not flow:break
                current=step(current,flow,direction)
                if current is None:break
                if k not in fits:continue
                d,z=difference(current,fits[k])
                if d>2.6 or z>.009:contradiction=True
                break
        if not contradiction:confirmed[t]=line
    return confirmed
