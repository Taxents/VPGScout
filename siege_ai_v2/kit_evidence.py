"""Read the two kit swatches on the FC scoreboard. No team inference from player names."""
import cv2
import numpy as np


def stripes(board):
    """The final narrow columns above the black clock carry the two kit colours."""
    if board is None:return None
    region,x,y=board
    if y<36 or y+14>region.shape[0] or x<0 or x+90>region.shape[1]:return None
    # The white panel locator can shift several pixels when one kit is white.
    left=x+89
    panel=region[y-35:y+14,left:x+102].astype(np.float32)
    upper,lower,clock=panel[2:14],panel[20:32],panel[37:49]
    if panel.shape[1]<2:return None
    a,b=np.median(upper,axis=0),np.median(lower,axis=0)
    valid=np.max(np.median(clock,axis=0),axis=1)<48
    diff=np.linalg.norm(a-b,axis=1)
    # Both neighbouring columns must show the same vertical split.
    good=valid[:-1]&valid[1:]&(np.minimum(diff[:-1],diff[1:])>=60)
    for row in (a,b):
        good&=np.linalg.norm(np.diff(row,axis=0),axis=1)<72
    if not good.any():return None
    k=int(np.argmax(np.where(good,diff[:-1]+diff[1:],-1)))
    return np.rint(np.stack([a[k:k+2].mean(0),b[k:k+2].mean(0)])).astype(int).tolist()


def consensus(samples,tags):
    """Use only the winning ordered OCR pair. Conflicting palettes invalidate the match."""
    hits=[(i,p) for i,h,a,p in samples if p and [h,a]==list(tags) and h and a and h!=a]
    if not hits:return dict(status='unreadable',samples=0)
    colors=np.asarray([p for i,p in hits],np.float32)
    center=np.median(colors,axis=0)
    good=np.max(np.linalg.norm(colors-center,axis=2),axis=1)<52
    times=[i for (i,p),ok in zip(hits,good) if ok]
    stable=len(times)>=4 and times[-1]-times[0]>=9 and good.mean()>=.80
    return dict(status='stable' if stable else 'inconsistent',samples=len(hits),agree=len(times),
                bgr=np.rint(center).astype(int).tolist(),span_s=round(times[-1]-times[0],2) if times else 0)


def assignment(kit,swatches):
    """Compare both possible assignments in Lab. Reject a weak or one-sided distinction."""
    if swatches.get('status')!='stable' or kit.home_lab is None or kit.away_lab is None:
        return dict(status='unresolved',reason='missing scoreboard or shirt samples')
    lab=cv2.cvtColor(np.array([swatches['bgr']],np.uint8),cv2.COLOR_BGR2LAB)[0].astype(float)
    shirts=np.stack([kit.home_lab[:3],kit.away_lab[:3]]).astype(float)
    dist=np.linalg.norm((lab[:,None]-shirts[None,:])*[.78,1.15,1.15],axis=2)
    if not np.isfinite(dist).all():return dict(status='unresolved',reason='invalid colour')
    flip=bool(np.trace(dist)>np.trace(dist[:,::-1]))
    costs=dist[:,::-1] if flip else dist
    margin=float(min(*(np.diag(costs[:,::-1])-np.diag(costs)),*(np.diag(costs[::-1])-np.diag(costs))))
    details=dict(margin=round(margin,2),costs=dist.round(1).tolist(),shirts=shirts.round(1).tolist())
    if margin<12 or np.max(np.diag(costs))>100 or np.linalg.norm(shirts[0]-shirts[1])<38:
        return dict(status='unresolved',reason='weak or conflicting match',**details)
    return dict(status='provisional',flip=flip,**details)
