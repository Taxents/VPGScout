"""Reconstruct long passes across tracking resets with continuous pitch flow."""
import numpy as np
from scipy.optimize import least_squares
from .state_geometry import Pose, METRES, ORIGIN



def apply(fs,a,b,data,solution):
    path,cs,model=solution
    for t in range(a,b+1):
        f=fs[t]
        k=(t-a)*5
        f['pan_prior']={key:f[key] for key in ('ball','camera_pose','motion30','supports') if key in f}
        f['flight3d']=dict(z=path[k][2],anchors=[a,b],pan=True)
        if a<t<b:
            f['ball']=[*path[k][:2],6]
            f['supports']=dict(f.get('supports',{}),ball=[a,b])
            c=cs[k]
            f['camera_pose']=[*c.xy.round(5).tolist(),round(float(c.scale),7),c.sigma]
        if t<b:
            f['flight3d']['samples']=path[k+1:k+5]
            if 'motion30' in f:f['motion30']=[p for p in f['motion30'] if p[0]!=22]
    fs[a]['pan_fit']=dict(end=b,data=data,model=model)


def recover(fs,rows,alternate,model,stats):
    if alternate is None:return
    for a,b in list(windows(fs)):
        if any('pan_prior' in f for f in fs[a:b+1]):continue
        data=proof(rows,alternate,a,b,model)
        result=solve(fs,a,b,data)
        if not result:continue
        stats['pan_weak']+=sum(f['ball'][2]==7 for f in fs[a:b+1])
        stats['pan_samples']+=b-a-1
        apply(fs,a,b,data,result)


def original(f):
    if 'pan_prior' not in f:return f
    row=f.copy()
    prior=row.pop('pan_prior')
    row.pop('pan_fit',None)
    row.pop('flight3d')
    for key in ('ball','camera_pose','motion30','supports'):row.pop(key,None)
    row.update(prior)
    return row


def restore_and_check(frames):
    base=[original(f) for f in frames]
    assert not any('pan_fit' in f or f.get('flight3d',{}).get('pan') for f in base)
    valid=set(windows(base))
    replay=[f.copy() for f in base]
    for a,f in enumerate(frames):
        if 'pan_fit' not in f:continue
        b=f['pan_fit']['end']
        data=f['pan_fit']['data']
        assert (a,b) in valid and all('pan_prior' not in r for r in replay[a:b+1])
        assert all(0<=x<960 and 0<=y<540 and .78<=q<=1
                   for key in ('main','peer') for scan in data[key] for x,y,q in scan)
        result=solve(base,a,b,data)
        assert result
        apply(replay,a,b,data,result)
    assert replay==frames
    return base

def cameras(left,right,flow,ratio,lens):
    a,b=np.array(left),np.array(right)
    f=np.array(flow)
    if not (60<=len(f)<=125 and len(f)%5==0 and f.shape[1]==4):return
    if not (.2<ratio<.85 and .0001<lens<.003 and .05<min(a[2],b[2])<=max(a[2],b[2])<.15):return
    if max(a[3],b[3])>1.1 or f[:,2].min()<45 or f[:,3].max()>10:return
    u=np.linspace(0,1,len(f)+1)
    scale=a[2]+(b[2]-a[2])*u
    delta=-f[:,:2]*METRES*scale[:-1,None]/[1,ratio]
    xy=a[:2]+np.vstack([np.zeros(2),np.cumsum(delta,axis=0)])
    error=b[:2]-xy[-1]
    if np.linalg.norm(error)>2.5 or np.linalg.norm(delta,axis=1).max()>1.4:return
    xy+=u[:,None]*error
    return [Pose(p,s,lens,ratio,1.35) for p,s in zip(xy,scale)]


def trajectory(left,right,n,params):
    drag,g,bend=params
    u=np.linspace(0,1,n+1)
    normal=(right-left)[::-1]*[-1,1]
    normal/=np.linalg.norm(normal)
    fraction=np.log1p(drag*u)/np.log1p(drag)
    path=left+(right-left)*fraction[:,None]
    path+=normal*(4*bend*u*(1-u))[:,None]
    return np.c_[path,.5*g*(n/30)**2*u*(1-u)]


def fit(left,right,cams,detections):
    l,r=(np.array([left[:2],right[:2]])-ORIGIN)*METRES
    n=len(cams)-1
    distance=np.linalg.norm(r-l)
    if not 24<distance<.74*n:return
    ray=[]
    for i,(c,points) in enumerate(zip(cams,detections,strict=True)):
        for x,y,q in points:
            if q>=.78 and 25<x<935 and 24<y<500:
                ground=c.ground([x,y])
                ray.append([i,q,*ground,*((c.centre[:2]-ground)/c.centre[2])])
    if len(ray)<.25*n:return
    v=np.array(ray)
    ids=v[:,0].astype(int)
    def residual(params):
        p=trajectory(l,r,n,params)[ids]
        return p[:,:2]-v[:,2:4]-p[:,2:]*v[:,4:]
    choices=[]
    for drag in [.4,2.4]:
        params=[drag,7.,0.]
        for limit in [6,4,3,2.5]:
            error=np.linalg.norm(residual(params),axis=1)
            selected={}
            for j in np.argsort(error+(1-v[:,1])):
                if error[j]<limit:selected.setdefault(ids[j],j)
            keep=list(selected.values())
            if len(keep)<.22*n:break
            params=least_squares(lambda x:np.r_[residual(x)[keep].ravel(),x[2]*2],params,loss='soft_l1',
                                 f_scale=.4,bounds=([.01,4.5,-1.5],[6,14,1.5])).x
        else:
            err=np.linalg.norm(residual(params)[keep],axis=1)
            ticks=sorted(map(int,selected))
            path=trajectory(l,r,n,params)
            # Smooth the horizontal residual at 30 Hz, with fixed contacts.
            target=np.zeros((n+1,2))
            target[ids[keep]]=-residual(params)[keep]
            weight=np.zeros(n+1)
            weight[ticks]=1
            D=np.diff(np.eye(n+1),2,axis=0)[:,1:-1]
            correction=np.linalg.solve(np.diag(weight[1:-1]+.3)+100*D.T@D,target[1:-1])
            path[1:-1,:2]+=correction
            choices.append((len(ticks)-err.mean()*5,path,ticks,params,err))
    if choices:return max(choices,key=lambda p:p[0])[1:]


def peer_arc(detections):
    """Check rise and descent independently in the second camera's pixels."""
    n=len(detections)-1
    pts=np.array([[i,x,y] for i,row in enumerate(detections) for x,y,q in row
                  if q>=.85 and 25<x<935 and 24<y<500],float)
    if len(pts)<.65*n:return
    paths=[]
    for j,(t,x,y) in enumerate(pts):
        chain=[j] if t<5 and y>120 else []
        for k in range(j-1,-1,-1):
            dt=t-pts[k,0]
            if dt>8:break
            if not dt or not paths[k] or len(paths[k])<len(chain):continue
            if abs(x-pts[k,1])>35*dt or abs(y-pts[k,2])>14*dt:continue
            if (t<.36*n and y>=pts[k,2]) or (t>.72*n and y<=pts[k,2]):continue
            chain=paths[k]+[j]
        paths.append(chain)
    for chain in sorted(paths,key=len,reverse=True):
        if len(chain)<.65*n:return
        track=pts[chain]
        if track[-1,0]<n-4:continue
        y=track[:,2]
        if min(y[0],y[-1])-min(y)<70:continue
        t=track[:,0]/n
        error=abs(np.polyval(np.polyfit(t,y,3),t)-y)
        if np.percentile(error,90)<12:return len(chain)


def windows(fs):
    for f in fs:
        info=f.get('fade',{}).get('proof')
        if not info or info.get('transition'):continue
        start,cut=info['span']
        if cut>=len(fs) or not fs[cut]['cut']:continue
        a=start-1
        while a>0 and fs[a]['live'] and fs[a]['ball'][2] in (6,7) and not fs[a]['cut']:a-=1
        if a<1 or cut-a>25 or sum(r['ball'][2]==7 for r in fs[a:cut] if r['live'])<6:continue
        # The existing ground projection may follow the rising ball for
        # several ticks. Seek the strike and first reversal after arrival.
        for lo in range(a,max(0,a-5),-1):
            if not fs[lo-1]['live'] or fs[lo]['cut']:break
            if fs[lo]['ball'][2]!=4 or not fs[lo].get('camera_pose'):continue
            for hi in range(cut,min(cut+7,len(fs)-1)):
                if not 12<=hi-lo<=25:continue
                if not fs[hi+1]['live'] or fs[hi+1]['cut'] or not fs[hi].get('camera_pose'):continue
                if fs[hi]['ball'][2]!=4 or fs[hi+1]['ball'][2] not in (1,3,4):continue
                block=fs[lo:hi+1]
                if any(not r['live'] or r.get('stop') or r.get('flight3d') or
                       r.get('contact_motion') or r.get('pan_prior') for r in block):continue
                if [lo+k for k,r in enumerate(block) if r['cut']]!=[cut]:continue
                ray=(np.array(fs[hi]['ball'][:2])-fs[lo]['ball'][:2])*METRES
                length=np.linalg.norm(ray)
                if length<24:continue
                def along(i):
                    return ((np.array(fs[i+1]['ball'][:2])-fs[i]['ball'][:2])*METRES)@ray/length
                if along(lo-1)>.9 or along(hi)>.9:continue
                yield lo,hi


def solve(fs,a,b,data):
    cs=cameras(fs[a]['camera_pose'],fs[b]['camera_pose'],data['flow'],data['ratio'],data['lens'])
    n=5*(b-a)
    if not cs or len(cs)!=n+1 or len(data['peer'])!=n+1:return
    out=fit(fs[a]['ball'],fs[b]['ball'],cs,data['main'])
    if not out:return
    path,ticks,params,err=out
    if len(ticks)<.75*n or ticks[0]>3 or ticks[-1]<n-3 or np.diff(ticks).max()>7:return
    if np.median(err)>.8 or np.percentile(err,90)>1.4 or max(err)>2:return
    if np.linalg.norm(np.diff(path,axis=0),axis=1).max()>1.45:return
    peer=peer_arc(data['peer'])
    if not peer:return
    model=dict(hits=len(ticks),peer=peer,error=np.percentile(err,[50,90,100]).round(4).tolist(),
               drag=round(float(params[0]),5),gravity=round(float(params[1]),5),bend=round(float(params[2]),5))
    path[:,:2]=path[:,:2]/METRES+ORIGIN
    return path.round(3).tolist(),cs,model


def proof(rows,alternate,a,b,model):
    def peaks(raw):
        return [[[x,y,q] for x,y,q in row[1] if q>=.78] for row in raw[5*a+2:5*b+3]]
    return dict(flow=[v[0] for v in rows[5*a+3:5*b+3]],main=peaks(rows),peer=peaks(alternate),
                lens=model['lens'],ratio=model['ratio'])

