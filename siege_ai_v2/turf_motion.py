"""Motion of static field features, independent of player motion."""
import cv2
import numpy as np
from .anonymous_projection import rectify
from .field_registration import markings


def prepare(frame):
    image=cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    mask=markings(image)
    mask[:90]=0
    mask[:205,670:]=0
    mask[:,:50]=0
    mask[:,910:]=0
    # Prefer extended markings over boots, labels and isolated glyphs.
    turf=(image[:,:,1].astype(float)>image[:,:,0]+15.).astype(np.float32)
    mask[cv2.blur(turf,(31,31))<.76]=0
    lines=cv2.HoughLinesP(mask,1,np.pi/180,26,minLineLength=50,maxLineGap=7)
    if lines is None:return gray,None
    chosen=np.zeros_like(mask)
    for x,y,u,v in lines.reshape(-1,4):
        cv2.line(chosen,(x,y),(u,v),255,10)
    pts=cv2.goodFeaturesToTrack(gray,180,.0008,9,mask=chosen,blockSize=7)
    return gray,pts


def displacement(prev,curr,model):
    """Fit translation and isotropic zoom in rectified screen coordinates."""
    return fit_track(track(prev,curr),model)


def track(prev,curr):
    """Bidirectionally checked optical flow, independent of the camera lens."""
    a,p=prev
    b,q=curr
    if p is None or q is None or len(p)<6:return
    opts=dict(winSize=(23,23),maxLevel=3)
    v,ok,err=cv2.calcOpticalFlowPyrLK(a,b,p,None,**opts)
    w,back,_=cv2.calcOpticalFlowPyrLK(b,a,v,None,**opts)
    use=(ok.ravel()>0)&(back.ravel()>0)&(err.ravel()<14)&(np.linalg.norm((w-p).reshape(-1,2),axis=1)<1.5)
    if use.sum()<6:return
    return p[use].reshape(-1,2),v[use].reshape(-1,2)


def fit_track(points,model):
    if points is None:return
    x,y=[rectify(g,model['lens'],model['ratio']) for g in points]
    _,inliers=cv2.estimateAffinePartial2D(y,x,ransacReprojThreshold=6)
    if inliers is None:return
    good=inliers.ravel().astype(bool)
    for _ in range(2):
        if good.sum()<6:return
        u=x[good];z=y[good]
        centred=z-z.mean(0)
        if np.any(np.ptp(u,axis=0)<[125,155]):return
        scale=float(np.sum((u-u.mean(0))*centred)/np.sum(centred**2))
        shift=np.median(u-z*scale,axis=0)
        error=np.linalg.norm(y*scale+shift-x,axis=1)
        good=error<6
    if not .94<scale<1.06 or good.sum()<6 or np.linalg.norm(shift)>100:return
    return [scale,shift.tolist(),int(good.sum()),round(float(np.median(error[good])),3)]


def extend(scene,fits):
    """Never cross a cut. Re-anchor at original fits and cap propagated uncertainty."""
    if not getattr(scene,'turf',None):return
    proposals={}
    for t,(scale,o,count,_) in sorted(fits.items()):
        if count==0:continue
        for step in (1,-1):
            s,x=scale,np.asarray(o)
            cost=0
            for dt in range(1,49):
                i=t+step*dt
                k=max(i,i-step)
                if (i in fits and fits[i][2]!=0) or k in scene.cuts or k not in scene.turf:break
                if not 0<=i<len(scene.live) or not scene.live[i]:break
                zoom,shift,n,e=scene.turf[k]
                if n<18 or e>1.6:break
                cost+=.02+e*.02
                if cost>1.5:break
                if step>0:
                    x=x+s*np.array(shift)
                    s*=zoom
                else:
                    s/=zoom
                    x=x-s*np.array(shift)
                if not .62*scene.model['scale']<s<1.28*scene.model['scale']:break
                proposals.setdefault(i,[]).append((cost,s,x))
    accepted={}
    for i,opts in proposals.items():
        err,s,x=min(opts,key=lambda z:z[0])
        if any(np.linalg.norm(x-u)>3 or abs(s-z)>.006 for _,z,u in opts):continue
        accepted[i]=(s,x,-2,err)
    # Leave short, already bridged camera gaps alone.
    for start in sorted(accepted):
        if start-1 in accepted and start not in scene.cuts:continue
        end=start+1
        while end in accepted and end not in scene.cuts:end+=1
        if sum(i not in fits for i in range(start,end))>=6:
            fits.update((i,accepted[i]) for i in range(start,end))
