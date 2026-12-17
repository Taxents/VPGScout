"""Two ballistic segments with a shared aerial touch and radar footprint evidence."""
import numpy as np
from .state_geometry import Pose,ORIGIN,METRES



def apply(fs,a,b,data,result):
    path=result['samples']
    for i in range(a,b+1):
        f=fs[i]
        j=5*(i-a)
        prior={k:f[k] for k in ('ball','supports','motion30') if k in f}
        arc=dict(z=path[j][2],anchors=[a,b],aerial_touch=True)
        row=dict(f,touch_prior=prior,flight3d=arc)
        if i<b:
            arc['samples']=path[j+1:j+5]
            if 'motion30' in f:row['motion30']=[r for r in f['motion30'] if r[0]!=22]
        if a<i<b:
            row['ball']=[*path[j][:2],6]
            row['supports']=dict(f['supports'],ball=result['radar'])
        fs[i]=row
    fs[a]['touch_fit']=[b,data,{k:v for k,v in result.items() if k!='samples'}]


def recover(fs,rows,peaks,model,stats):
    if peaks is None:return
    trials=[]
    for a,m,b in windows(fs):
        data=collect(rows,peaks,a,b,model)
        result=solve(fs,a,m,b,data)
        if result:trials.append((result['ray_error'],a,m,b,data,result))
    for _,a,m,b,data,result in sorted(trials):
        if any(f.get('flight3d') for f in fs[a:b+1]):continue
        apply(fs,a,b,data,result)
        stats['aerial_touches']+=1
        stats['aerial_positions']+=b-a-1


def original(f):
    if 'touch_prior' not in f:return f
    row=f.copy()
    row.update(row.pop('touch_prior'))
    row.pop('touch_fit',None)
    row.pop('flight3d')
    return row


def restore_and_check(frames):
    base=[original(f) for f in frames]
    assert not any('touch_fit' in f or f.get('flight3d',{}).get('aerial_touch') for f in base)
    valid=set(windows(base))
    replay=base.copy()
    for a,f in enumerate(frames):
        if 'touch_fit' not in f:continue
        b,data,meta=f['touch_fit']
        m=meta['contact']
        assert (a,m,b) in valid and not any(g.get('flight3d') for g in replay[a:b+1])
        result=solve(base,a,m,b,data)
        assert result
        apply(replay,a,b,data,result)
    assert replay==frames
    return base

def basis(t,k,n):
    # Three key positions plus horizontal curvature on each side.
    first=t<=k
    u=np.where(first,t/k,(t-k)/(n-k))
    weight=np.where(first,u,1-u)
    return np.c_[weight,u*(1-u)*first,u*(1-u)*~first],np.where(first,1-u,0),np.where(first,0,u)


def fit(ground,centres,feet,k):
    n=len(ground)-1
    t=np.arange(n+1)
    valid=np.isfinite(feet[:,0])
    direction=(centres[:,:2]-ground)/centres[:,2:]
    def design(t):
        B,left,right=basis(t,k,n)
        offset=left[:,None]*ground[0]+right[:,None]*ground[-1]
        xy=np.zeros((len(t),2,8))
        xy[:,0,:3]=xy[:,1,3:6]=B
        z=np.zeros((len(t),8))
        z[:,6]=B[:,0]
        z[:,7]=(B[:,1]*k*k+B[:,2]*(n-k)**2)/72
        return xy,z,offset,.11*(left+right)
    xy,z,base,low=design(t)
    rays=xy-direction[:,:,None]*z[:,None]
    target=ground+direction*low[:,None]-base
    # Penalize horizontal acceleration equally for arcs of different lengths.
    bend=[0,12/k**2,12/(n-k)**2]
    A=np.vstack([rays.reshape(-1,8),1.6*xy[valid].reshape(-1,8),
                 np.diag([*bend,*bend,.33,.23])])
    y=np.r_[target.ravel(),1.6*(feet[valid]-base[valid]).ravel(),np.zeros(6),.33*2,.23*9]
    coef=np.linalg.lstsq(A,y,rcond=None)[0]
    err=np.linalg.norm(rays@coef-target,axis=1)
    residual=np.linalg.norm((xy@coef+base-feet)[valid],axis=1)
    M,Z,p,h=design(np.arange(5*n+1)/5)
    return np.c_[M@coef+p,Z@coef+h],coef[-1],err,residual


def measurements(fs,a,b,data):
    ground=(np.array([f['ball'][:2] for f in fs[a:b+1]])-ORIGIN)*METRES
    cams=[Pose(np.array([x,y]),s,data['lens'],data['ratio'],e)
          for x,y,s,e in (f['camera_pose'] for f in fs[a:b+1])]
    centres=np.array([c.centre for c in cams])
    feet=np.full_like(ground,np.nan)
    for i,scan in enumerate(data['radar']):
        valid=[]
        direction=(centres[i,:2]-ground[i])/centres[i,2]
        for x,y,u,v,q in scan:
            if not (12<=x<=211 and 8<=y<=119 and 0<=max(u,v)<=35 and 165<=q<=255):continue
            p=(np.array([x,y])-ORIGIN)*METRES
            height=(p-ground[i])@direction/(direction@direction)
            if -.4<=height<=14 and np.linalg.norm(ground[i]+direction*height-p)<1.25:valid.append(p)
        if len(valid)==1:feet[i]=valid[0]
    return ground,centres,feet,cams


def collect(rows,peaks,a,b,model):
    return dict(lens=model['lens'],ratio=model['ratio'],
                pixels=[[p for p in rows[5*i+2][1] if p[2]>=.3] for i in range(a,b+1)],
                radar=[[list(map(int,p[:5])) for p in peaks[i] if p[4]>=165] for i in range(a,b+1)])


def near(f,xy):
    return min((np.linalg.norm((np.array(p[1:3])-ORIGIN)*METRES-xy)
                for side in ('team','other') for p in f[side] if p[3]!=7),default=100.)


def windows(fs):
    # Find the down-up reversal of an aerial contest on the image plane.
    def usable(f):
        return (f['live'] and not f.get('stop') and f.get('camera_pose') and
                f['ball'][2] in (2,4,7) and not any(f.get(k) for k in
                ('goal_region','flight3d','contact_motion','paired_ground','reset_link')))
    start=0
    bounds=[]
    for i,f in enumerate(fs):
        if not usable(f) or f['cut']:
            start=i if usable(f) else i+1
            bounds=[]
        if i<start or f['ball'][2]!=4:continue
        pos=(np.array(f['ball'][:2])-ORIGIN)*METRES
        if near(f,pos)>1.65:continue
        for a,p in bounds:
            if not 14<=i-a<=32 or np.linalg.norm(p-pos)<23:continue
            for m in range(a+8,i-5):
                if fs[m]['ball'][2]!=4:continue
                y=fs[m]['ball'][1]
                if all(y-fs[j]['ball'][1]>3 for j in (m-2,m+2)) and all(
                    y>=fs[j]['ball'][1] for j in (m-1,m+1)):
                    yield a,m,i
        bounds=[(t,x) for t,x in bounds if i-t<32]+[(i,pos)]


def solve(fs,a,m,b,data):
    n=b-a
    k=m-a
    if not (.0001<data['lens']<.003 and .2<data['ratio']<.85):return
    if any(len(data[key])!=n+1 for key in ('pixels','radar')):return
    ground,centres,feet,cams=measurements(fs,a,b,data)
    valid=np.isfinite(feet[:,0])
    if not valid[k] or valid[:k].sum()<4 or valid[k+1:].sum()<2:return
    if near(fs[m],feet[k])>2.25:return
    path,g,err,res=fit(ground,centres,feet,k)
    if not (5<g<14 and np.isfinite(path).all() and err.max()<1.8 and
            np.median(err)<.9 and res.max()<2 and np.median(res)<1):return
    if np.any((path[:,:2]<-1)|(path[:,:2]>[106,69])):return
    z=path[:,2]
    h=z[5*k]
    if not (1.35<h<2.8 and h+1.6<max(z[:5*k])<13 and h+.5<max(z[5*k:])<9):return
    velocity=np.diff(path,axis=0)*30
    if np.linalg.norm(velocity,axis=1).max()>40:return
    for v in (velocity[:5*k],velocity[5*k:]):
        if v[0,:2]@v[-1,:2]<0 or np.linalg.norm(v[-1,:2]-v[0,:2])>14:return
    errors=[]
    pixels=[]
    for cam,p,scan in zip(cams,path[::5],data['pixels'],strict=True):
        uv=cam.project(p)
        e,pt=min(((np.linalg.norm(uv-[x,y]),[x,y]) for x,y,q in scan
                  if 0<=x<960 and 0<=y<540 and .3<=q<=1),default=(999,None))
        errors.append(e)
        pixels.append(pt if e<=40 else uv)
    if (errors[k]>32 or np.median(errors)>26 or sum(e<=40 for e in errors)<.87*len(errors)):return
    # Correct small camera registration offsets without changing height or
    # forcing an occluded frame onto the strongest unrelated image peak.
    from scipy.interpolate import CubicSpline
    from scipy.ndimage import gaussian_filter1d
    time=np.arange(len(path))/5
    screen=CubicSpline(np.arange(n+1),pixels)(time)
    offsets=[]
    for i,(pt,p) in enumerate(zip(screen,path)):
        j=min(n-1,i//5)
        w=i/5-j
        l,r=cams[j:j+2]
        cam=Pose(l.xy*(1-w)+r.xy*w,l.scale*(1-w)+r.scale*w,l.lens,l.ratio,l.sigma)
        offsets.append(cam.at_height(pt,p[2])-p[:2])
    delta=gaussian_filter1d(offsets,2.8,axis=0)
    delta*=np.minimum(1,np.minimum(time,n-time)/.85)[:,None]
    if np.linalg.norm(delta,axis=1).max()>1.6:return
    path[:,:2]+=delta
    res=np.linalg.norm((path[::5,:2]-feet)[valid],axis=1)
    if res.max()>2.8 or np.median(res)>1.2:return
    if np.any((path[:,:2]<-1)|(path[:,:2]>[106,69])):return
    if np.linalg.norm(np.diff(path,axis=0),axis=1).max()>1.33:return
    post=[np.linalg.norm(c.project(p)-uv) for c,p,uv,e in zip(cams,path[::5],pixels,errors) if e<=40]
    # Require a smoother horizontal track including the joins at the touch.
    def acceleration(x):return np.linalg.norm(np.diff(x,n=2,axis=0),axis=1)
    old=acceleration(ground)
    new=acceleration(path[::5,:2])
    if new.max()>old.max() or new.sum()>.75*old.sum():return
    path[:,:2]=path[:,:2]/METRES+ORIGIN
    return dict(samples=path.round(4).tolist(),contact=m,gravity=round(float(g),4),
                radar=(np.flatnonzero(valid)+a).tolist(),residual=round(float(res.max()),4),
                ray_error=round(float(np.median(err)),4),pixel_error=round(float(np.median(post)),3))

