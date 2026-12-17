"""Cross-team camera projection using unidentified formations. All units in HUD pixels."""
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


def players(row,side):
    return np.array([[x,y] for x,y,h,q,k,conf in row if k==side and q>=.6 and conf>=.62],
                    dtype=float).reshape(-1,2)


def rectify(feet,lens,ratio):
    p=feet-[480,270]
    return p/[1,ratio]/(1+lens*p[:,1:2])


def match(points,dots,limit):
    cost=cdist(points,dots)
    i,j=linear_sum_assignment(np.where(cost<=limit,cost,1000))
    good=cost[i,j]<=limit
    return i[good],j[good],cost[i[good],j[good]]


def calibrate(feet,dots,lens=.0011,ratio=.43,scale=.088,*,max_points=11):
    """Vote for translation, then refine pan and zoom using distinct inliers."""
    if min(len(feet),len(dots))<5 or max(len(feet),len(dots))>max_points:return
    p=rectify(feet,lens,ratio)
    fits=[]
    for s in scale*np.array([1.,.905,1.095]):
        shifts=(dots[None,:,:]-s*p[:,None,:]).reshape(-1,2)
        dist=cdist(shifts,shifts)
        votes=(dist<=4).sum(axis=1)
        if votes.max()<4:continue
        origin=shifts[dist[votes.argmax()]<=4].mean(axis=0)
        for limit in (4.,2.8,2.4):
            i,j,errors=match(p*s+origin,dots,limit)
            if len(i)<5:break
            x=p[i]-p[i].mean(0)
            if np.ptp(x[:,0])<190 or np.ptp(x[:,1])<120:break
            s=np.sum(x*(dots[j]-dots[j].mean(0)))/np.sum(x*x)
            if not .77*scale<s<1.23*scale:break
            origin=(dots[j]-p[i]*s).mean(axis=0)
        else:
            errors=np.linalg.norm(p[i]*s+origin-dots[j],axis=1)
            if errors.max()>2.6 or np.median(errors)>1.45:continue
            fits.append((len(i),-errors.mean(),s,origin,i,j))
    if not fits:return
    n,neg,s,origin,i,j=max(fits,key=lambda f:f[:2])
    if any(m>=n and np.linalg.norm(o-origin)>3 for m,_,_,o,_,_ in fits):return
    return dict(n=n,mean=float(-neg),scale=float(s),origin=origin.tolist(),lens=lens,ratio=ratio,
                anchors=dots[j].tolist(),feet=feet[i].tolist())


def project(feet,fit):
    p=rectify(feet,fit['lens'],fit['ratio'])*fit['scale']+fit['origin']
    return p[(p[:,0]>=13)&(p[:,0]<=210)&(p[:,1]>=11)&(p[:,1]<=116)&
             (cdist(p,fit['anchors']).min(axis=1)<=42)]


def learn(feet,rows,accepted,stop,disc_masks=None):
    """Choose one kit and estimate perspective from early anonymous disc matches."""
    groups=[[],[]]
    for i in range(0,min(stop,len(rows)),6):
        if not accepted[i]:continue
        r=rows[i]
        dots=r[(r[:,3]>=215 if disc_masks is None else disc_masks[i]),:2].astype(float)
        for side in range(2):
            fit=calibrate(players(feet[i],side),dots)
            if fit and fit['n']>=7:groups[side].append(fit)
    side=int(len(groups[1])>len(groups[0]))
    fits=groups[side]
    if len(fits)<20 or len(fits)<4*len(groups[1-side]):return
    model=refine(fits)
    if model:return dict(model,side=side,supports=list(map(len,groups)),stop=stop)


def refine(fits):
    from scipy.optimize import least_squares
    # Eliminate per-frame translation and scale before fitting shared parameters.
    def residual(params):
        lens,ratio=params
        out=[]
        for fit in fits:
            x=rectify(np.array(fit['feet']),lens/1000,ratio)
            x-=x.mean(axis=0)
            y=np.array(fit['anchors'],dtype=float)
            y-=y.mean(axis=0)
            out.append((x*np.sum(x*y)/np.sum(x*x)-y).ravel())
        return np.concatenate(out)
    result=least_squares(residual,[1.1,.43],bounds=([.3,.3],[1.8,.7]),loss='soft_l1')
    if not result.success or result.active_mask.any():return
    return dict(lens=float(result.x[0]/1000),ratio=float(result.x[1]),
                scale=float(np.median([f['scale'] for f in fits])))


def infer(feet,rows,accepted,cuts,model,disc_masks=None):
    """Keep distinct on-camera positions with independent support on both sides in time."""
    from .hud_recovery import links
    if not len(feet)==len(rows)==len(accepted):raise ValueError('Different sample counts')
    cuts=set(cuts)
    out=[[] for _ in rows]
    if not model:return out,[None]*len(rows)
    raw=[]
    transforms=[]
    side=model['side']
    for i,r in enumerate(rows):
        fit=None
        if accepted[i]:
            dots=r[(r[:,3]>=215 if disc_masks is None else disc_masks[i]),:2].astype(float)
            fit=calibrate(players(feet[i],side),dots,model['lens'],model['ratio'],model['scale'])
        if fit and (fit['n']<6 or fit['mean']>1.45):fit=None
        transforms.append(fit)
        points=project(players(feet[i],1-side),fit) if fit else np.empty((0,2))
        raw.append(points if len(points)<=11 else np.empty((0,2)))
    prev={}
    for i in range(1,len(raw)):
        current={} if i in cuts else dict(links(raw[i-1],raw[i],5))
        for a,b in prev.items():
            if b not in current:continue
            u,v,w=raw[i-2][a],raw[i-1][b],raw[i][current[b]]
            if np.linalg.norm(u+w-2*v)<=4:
                out[i-1].append(v.round(2).tolist())
        prev=current
    return out,transforms


def supplement(frames,observed):
    """Keep HUD evidence first. Camera additions cannot start an identity path."""
    merged=[]
    for frame,points in zip(frames,observed,strict=True):
        extras=[]
        for p in points:
            if any(np.linalg.norm(np.subtract(q[:2],p))<4 for q in frame):continue
            if sum(np.linalg.norm(np.subtract(q,p))<3 for q in points)>1:continue
            extras.append([*p,None,'camera'])
        merged.append(frame+extras if len(frame)+len(extras)<=11 else frame.copy())
    return merged
