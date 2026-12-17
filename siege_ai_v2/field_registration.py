"""Independent translation and zoom from rendered field markings.

The broadcast lens and aspect are priors, not per-frame radar correspondences.
Pitch coordinates follow the same 194 x 106 HUD convention as Scene.
"""
import cv2
import numpy as np
from .anonymous_projection import rectify

DEFAULT=dict(scale=.095,ratio=.43,lens=.0011)


def markings(frame):
    # Extract thin neutral bright ridges against the local turf.
    b,g,r=cv2.split(frame)
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    high=cv2.morphologyEx(gray,cv2.MORPH_TOPHAT,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(11,11)))
    mask=((high>=24)&(gray>108)&(r>78)).astype(np.uint8)*255
    h,w=mask.shape
    mask[:int(.08*h)]=0
    mask[int(.78*h):,int(.40*w):int(.60*w)]=0
    mask[int(.87*h):]=0
    mask[:int(.18*h),:int(.20*w)]=0
    return cv2.resize(mask,(960,540),interpolation=cv2.INTER_AREA)


def templates():
    # Coordinates are relative to the halfway line or penalty-area front edge.
    angle=np.linspace(0,2*np.pi,80,endpoint=False)
    yield "circle",111.,np.array([9.15*np.cos(angle),9.15*np.sin(angle)])
    for sign,name in ((1,"left"),(-1,"right")):
        x=np.linspace(-16.5,0,20)
        y=np.linspace(-9.16,9.16,20)
        arc=np.linspace(-.9,.9,20)
        yield name,111-sign*36*194/105,np.array([
            sign*np.r_[x,x,np.full(20,-11.),-5.5+9.15*np.cos(arc)],
            np.r_[np.full(20,20.16),np.full(20,-20.16),y,9.15*np.sin(arc)]])


PATTERNS=list(templates())


def support(mask,shape,centre,cy,s,lens,ratio):
    px=centre+shape[0]*194/105/s[:,None]
    py=(cy[:,None]+shape[1]*106/68/s[:,None])*ratio
    z=1-lens*py
    xx=np.rint(px/z+480).astype(np.int32)
    yy=np.rint(py/z+270).astype(np.int32)
    valid=(xx>=0)&(xx<960)&(yy>=0)&(yy<540)
    hit=(mask[yy.clip(0,539),xx.clip(0,959)]>80)&valid
    return hit.reshape(len(s),4,-1).mean(2)


def fit_lines(frame,model=None):
    return fit_mask(markings(frame),model)


def fit_mask(mask,model=None):
    """Defer only the lens-dependent fit when the camera already measured this mask."""
    m=model or DEFAULT
    lens,ratio=m["lens"],m["ratio"]
    lines=cv2.HoughLinesP(mask,1,np.pi/360,55,minLineLength=90,maxLineGap=12)
    if lines is None:return
    soft=cv2.dilate(mask,np.ones((5,5),np.uint8))
    coarse=cv2.dilate(soft,np.ones((9,9),np.uint8))
    candidates=[]
    axes=[]
    for x,y,u,v in sorted(lines.reshape(-1,4),key=lambda p:-abs(int(p[3])-int(p[1]))):
        if abs(u-x)>.46*abs(v-y):continue
        axis=rectify(np.array([[x,y],[u,v]],float),lens,ratio)[:,0]
        if abs(axis[0]-axis[1])>13:continue
        centre=axis.mean()
        if any(abs(centre-q)<9 for q in axes):continue
        axes.append(centre)
        if len(axes)>4:break
        # The point where the centre line intersects the circle or the
        # penalty arc constrains the y coordinate even if touchlines are off screen.
        for name,anchor,shape in PATTERNS:
            if name=="left" and centre>290 or name=="right" and centre< -290:continue
            scales=m["scale"]*np.linspace(.77,1.25,13)
            ys=np.arange(40,510,8)
            sy,zoom=np.meshgrid(ys,scales)
            dy=(sy.ravel()-270)
            cy=dy/(1+lens*dy)/ratio
            s=zoom.ravel()
            rough=support(coarse,shape[:,::4],centre,cy,s,lens,ratio).mean(1)
            if rough.max()<.55:continue
            top=np.argpartition(rough,-10)[-10:]
            offsets=np.array([(a,b) for a in (-4,0,4) for b in (-.02,0,.02)])
            dy=(dy[top,None]+offsets[:,0]).ravel()
            cy=dy/(1+lens*dy)/ratio
            s=(s[top,None]+m["scale"]*offsets[:,1]).ravel()
            parts=support(soft,shape,centre,cy,s,lens,ratio)
            score=parts.mean(1)
            idx=int(np.argmax(score))
            if score[idx]<.68 or (parts[idx]>.50).sum()<3:continue
            if name!="circle" and parts[idx,3]<.55:continue
            origin=np.array([anchor-centre*s[idx],64-cy[idx]*s[idx]])
            if 10<=origin[0]<=212 and 6<=origin[1]<=122:
                candidates.append((float(score[idx]),name,float(s[idx]),origin))
    if not candidates:return
    candidates.sort(key=lambda c:-c[0])
    score,name,s,o=candidates[0]
    if any(v>=score-.08 and np.linalg.norm(q-o)>4 for v,_,_,q in candidates[1:]):return
    return s,o,name,score
