"""Camera rays through scoreboard fades, with player numbering allowed to reset."""
import numpy as np
from .state_geometry import Pose,ORIGIN,METRES


def collect(rows,cams,a,b):
    if a not in cams or b not in cams:return
    l,r=cams[a],cams[b]
    if abs(l.scale-r.scale)>.004 or max(l.sigma,r.sigma)>1.1:return
    frames=rows[5*a+2:5*b+3]
    flow=np.asarray([row[0] for row in frames[1:]])
    if flow[:,2].min()<45 or flow[:,3].max()>10:return
    v=-flow[:,:2]*METRES*l.scale/[1,l.ratio]
    error=r.xy-l.xy-v.sum(0)
    if np.linalg.norm(error)>1.1:return
    out=[]
    for i,row in enumerate(frames):
        u=i/(5*(b-a))
        xy=l.xy+v[:i].sum(0)+u*error
        cam=Pose(xy,(1-u)*l.scale+u*r.scale,l.lens,l.ratio,1.)
        rays=[]
        for x,y,q in row[1]:
            if q>=.55 and 32<x<925 and 27<y<495:
                rays.append([*cam.ground([x,y]).round(5).tolist(),float(q)])
        out.append([cam.centre.round(5).tolist(),rays])
    return out


def altitude(time,heights,start):
    """Select a resting ball, one arc or two arcs meeting at the turf."""
    duration=time[-1]
    mask=np.isfinite(heights)
    y=heights[mask]
    t=time[mask]
    if y.max()<.42 and start is None:return np.zeros_like(time),[],None
    if t[0]>.1 or duration-t[-1]>.1:return
    z0=start if start is not None else max(0.,float(y[0]))
    z1=max(0.,float(y[-1]))
    def arc(time,l,r,h0,h1):
        u=(time-l)/(r-l)
        return h0*(1-u)+h1*u,.5*(time-l)*(r-time)
    fits=[]
    for k in [None,*range(5,len(time)-5)]:
        if k is not None and (not mask[k] or heights[k]>.45 or min(z0,z1)<.9):continue
        ranges=[(0,len(time)-1,z0,z1)] if k is None else [(0,k,z0,0),(k,len(time)-1,0,z1)]
        z=np.zeros_like(time)
        gs=[]
        for left,right,h0,h1 in ranges:
            sl=slice(left,right+1)
            base,B=arc(time[sl],time[left],time[right],h0,h1)
            ok=mask[sl]
            if ok.sum()<4:break
            g=(np.dot(B[ok],heights[sl][ok]-base[ok])+.003*9.8)/(np.dot(B[ok],B[ok])+.003)
            if not 4.5<=g<=16:break
            gs.append(round(float(g),4))
            z[sl]=base+B*g
        if len(gs)!=len(ranges):continue
        err=np.abs(z[mask]-y)
        if err.max()>.58 or np.median(err)>.21:continue
        fits.append((np.mean(err**2)+.01*len(gs),z,gs,k))
    if fits:return min(fits,key=lambda v:v[0])[1:]


def fit(left,right,views,start):
    n=len(views)-1
    if n not in (15,20,25,30,35,40):return
    endpoints=(np.array([left[:2],right[:2]])-ORIGIN)*METRES
    if np.linalg.norm(endpoints[0]-endpoints[1])>n*.95:return
    line=np.linspace(*endpoints,n+1)
    heights=np.full(n+1,np.nan)
    targets={}
    for i,(camera,rays) in enumerate(views):
        c=np.array(camera)
        if not 15<c[2]<80:return
        choices=[]
        for x,y,q in rays:
            g=np.array([x,y])
            v=(c[:2]-g)/c[2]
            h=np.dot(v,line[i]-g)/np.dot(v,v)
            err=np.linalg.norm(g+h*v-line[i])
            if -.58<=h<=12 and err<1.85 and .55<=q<=1:
                choices.append((err+2*(1-q),g,v,h,q))
        choices.sort(key=lambda v:v[0])
        if not choices or len(choices)>1 and choices[1][0]-choices[0][0]<.35:continue
        _,g,v,h,q=choices[0]
        heights[i]=h
        targets[i]=(g,v,q)
    if len(targets)<.78*(n+1) or sum(q>.82 for g,v,q in targets.values())<.65*n:return
    if np.diff([0,*targets,n]).max()>6:return
    solution=altitude(np.arange(n+1)/30,heights,start)
    if solution is None:return
    z,gravity,impact=solution
    observed=np.array([g+v*z[i] for i,(g,v,_) in targets.items()])
    ids=np.array(list(targets))
    w=np.zeros(n+1)
    w[ids]=1
    D=np.diff(np.eye(n+1),2,axis=0)[:,1:-1]
    rhs=np.zeros_like(line)
    rhs[ids]=observed-line[ids]
    path=line.copy()
    path[1:-1]+=np.linalg.solve(np.diag(w[1:-1]+.28)+28*D.T@D,rhs[1:-1])
    err=np.linalg.norm(path[ids]-observed,axis=1)
    if np.median(err)>.55 or err.max()>1.55:return
    if np.linalg.norm(np.diff(np.c_[path,z],axis=0),axis=1).max()>1.35:return
    samples=np.c_[path/METRES+ORIGIN,z].round(3).tolist()
    return samples,dict(gravity=gravity,impact=impact,count=len(ids),error=round(float(err.max()),4))


def recover(fs,rows,cams,stats):
    for f in fs:
        info=f.get('fade',{}).get('proof')
        if not info or info.get('transition'):continue
        a,b=info['span']
        a-=1
        if not 3<=b-a<=8 or fs[a+1]['cut']:continue
        if fs[a]['ball'][2] not in (1,3,4) or fs[b]['ball'][2] not in (1,3,4):continue
        if any(r['ball'][2]!=7 or r.get('flight3d') for r in fs[a+1:b]):continue
        if fs[b].get('flight3d') or any(r.get('stop') for r in fs[a:b+1]):continue
        views=collect(rows,cams,a,b)
        if not views:continue
        initial=fs[a].get('flight3d',{}).get('z')
        solution=fit(fs[a]['ball'],fs[b]['ball'],views,initial)
        if not solution:continue
        path,model=solution
        info['ball_camera']=dict(views=views,model=model,initial=initial)
        for t in range(a,b+1):
            row=fs[t]
            i=5*(t-a)
            if a<t<b:
                row.setdefault('reconstruction',{})['22']=dict(method='fade_camera',previous=row['ball'],
                                                              anchors=[[a,22],[b,22]])
                row['ball']=[*path[i][:2],6]
                row['supports']['ball']=[a,b]
                stats['fade_camera']+=1
            arc=row.setdefault('flight3d',dict(z=path[i][2],anchors=[a,b],fade=True))
            if t<b:
                arc['samples']=path[i+1:i+5]
                if 'motion30' in row:row['motion30']=[p for p in row['motion30'] if p[0]!=22]


def verify(fs,a,b):
    proof=fs[a+1]['fade']['proof']
    assert proof['span']==[a+1,b] and not proof.get('transition')
    assert all(fs[t]['ball'][2] in (1,3,4) for t in (a,b))
    data=proof['ball_camera']
    assert len(data['views'])==5*(b-a)+1
    path,model=fit(fs[a]['ball'],fs[b]['ball'],data['views'],data['initial'])
    assert model==data['model']
    for t in range(a,b+1):
        i=5*(t-a)
        if a<t<b:
            assert fs[t]['ball']==[*path[i][:2],6]
            assert fs[t]['reconstruction']['22']['previous'][2]==7
        assert fs[t]['flight3d']['z']==path[i][2]
        if t<b:assert fs[t]['flight3d']['samples']==path[i+1:i+5]
