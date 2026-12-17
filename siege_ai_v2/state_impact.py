"""Join a descending corner and a clearance using the observed image reversal."""
import numpy as np
from .state_corner_flight import box,project,tilt
from .state_geometry import METRES,ORIGIN


def trace(rows,a):
    # Four calibrated images, one per tick. Follow the small ball between them.
    poses=[box(rows[i][4]) for i in range(a,a+16,5)]
    if not all(poses):return
    peaks=[]
    for row in rows[a:a+16]:
        nearby=[q for q in row[1] if 140<q[0]<500 and 40<q[1]<230 and q[2]>=.25]
        if peaks:nearby=[q for q in nearby if np.linalg.norm(np.subtract(q[:2],peaks[-1][:2]))<19]
        if not nearby:return
        peaks.append(max(nearby,key=lambda q:q[2]))
    return dict(poses=poses,peaks=peaks)


def fit(poses,peaks,sine,height,velocity,gravity,target,seconds):
    """Both arcs pass through the same point. Only their velocities may differ."""
    if len(poses)!=4 or len(peaks)!=16 or seconds<=.6:return
    q=np.asarray(peaks)
    k=int(q[:,1].argmax())
    if not 2<=k<=4 or q[k,2]<.25 or np.min(np.delete(q[:,2],k))<.72:return
    if np.any(np.diff(q[:k+1,1])<=0) or np.any(np.diff(q[k:,1])>=0):return
    if np.linalg.norm(np.diff(q[:,:2],axis=0),axis=1).max()>19 or q[k,1]-q[-1,1]<65:return
    if not .3<sine<.46 or not 5<=gravity<=15:return
    rays=[]
    for i,peak in enumerate(peaks):
        l=min(i//5,2)
        u=i/5-l
        p=(1-u)*np.array(poses[l])+u*np.array(poses[l+1])
        rays.append(project(p,sine,peak[:2]))
    ground,centres=map(np.array,zip(*rays))
    if not np.isfinite(centres).all() or np.linalg.norm(np.diff(centres,axis=0),axis=1).max()>2:return
    vec=(centres[:,:2]-ground)/centres[:,2:]
    t=np.arange(16)/30
    z=height+velocity*t-.5*gravity*t*t
    origin=ground[k]+vec[k]*z[k]
    if not 1.45<z[k]<3.65 or not 0<origin[0]<12 or abs(origin[1]-34)>10:return
    # Fit one acceleration to the outgoing rays with a fixed landing marker.
    duration=seconds-t[k]
    dt=t[k:]-t[k]
    u=dt/duration
    xy=origin+(target-origin)*u[:,None]
    h=z[k]*(1-u)
    B=.5*dt*(duration-dt)
    A=B[:,None]*vec[k:]
    g=np.sum(A*(xy-ground[k:]-h[:,None]*vec[k:]))/np.sum(A*A)
    z[k:]=h+B*g
    err=np.linalg.norm(ground[k:]+vec[k:]*z[k:,None]-xy,axis=1)
    if not 6<g<19 or err.max()>.85 or np.median(err)>.4:return
    if not 7<np.linalg.norm(target-origin)/duration<32:return
    return k,origin,z[k],float(g),float(err.max())


def solve(fs,a,proof,launch):
    f=fs[a]
    incoming=f['flight3d']
    hits=fs[incoming['anchors'][0]]['corner_flight']['hits']
    tilts=[tilt(p) for t,p,q in hits if p[-1]>0 and .3<tilt(p)<.46]
    if len(tilts)<3:return
    z=incoming['z']
    gravity=incoming['gravity']
    v=6*(z-fs[a-1]['flight3d']['z'])-gravity/12
    if v>=0:return
    target=np.array(launch['target'])
    landing=launch['landing']
    if not 8<=landing-a<=26:return
    fit_result=fit(**proof,sine=float(np.median(tilts)),height=z,velocity=v,
                   gravity=gravity,target=target,seconds=(landing-a)/6)
    if fit_result is None:return
    k,origin,h,g,e=fit_result
    start=(np.array(f['ball'][:2])-ORIGIN)*METRES
    if np.linalg.norm(origin-start)>1.3*k:return
    duration=((landing-a)*5-k)/30
    result=[]
    for i in range((landing-a)*5+1):
        if i<k:
            xy=start+(origin-start)*i/k
            height=z+v*i/30-.5*gravity*(i/30)**2
        else:
            t=(i-k)/30
            xy=origin+(target-origin)*t/duration
            height=h*(1-t/duration)+.5*g*t*(duration-t)
        result.append([*(xy/METRES+ORIGIN).round(3).tolist(),round(float(height),3)])
    if max(p[2] for p in result)>16:return
    if np.linalg.norm(np.diff(np.array(result)[:,:2],axis=0)*METRES,axis=1).max()>1.47:return
    return result,dict(offset=k,gravity=round(g,3),error=round(e,4))


def recover(fs,rows,stats):
    for b,f in enumerate(fs):
        launch=f.get('reconstruction',{}).get('22',{})
        if launch.get('method')!='launch' or launch['start']!=b or b<3:continue
        a=b-2
        if not all(row.get('flight3d',{}).get('corner') for row in fs[a-1:b-1]):continue
        if not f['cut'] or fs[a+1]['ball'][2]!=7 or 'fade' not in fs[a+1]:continue
        if fs[a+1]['fade']['span'][1]!=b or fs[a+1].get('flight3d'):continue
        if any(not r['live'] or r.get('stop') for r in fs[a:launch['landing']+1]):continue
        if any(r.get('reconstruction',{}).get('22',{}).get('method')!='launch'
               or r['ball'][2]!=6 for r in fs[b:launch['landing']+1]):continue
        proof=trace(rows,a*5+2)
        if not proof or not np.array_equal([p[:2] for p in proof['peaks'][8:]],launch['rise'][:8]):continue
        sol=solve(fs,a,proof,launch)
        if not sol:continue
        path,model=sol
        left=fs[a]['flight3d']['anchors'][0]
        right=launch['anchors'][0][0]
        fs[a]['impact']=dict(proof=proof,model=model,launch=launch)
        for t in range(a,launch['landing']+1):
            row=fs[t]
            i=5*(t-a)
            if t>a:
                row.setdefault('reconstruction',{})['22']=dict(method='impact',start=a,
                        previous=row['ball'],anchors=[[left,22],[right,22]])
                row['ball']=[*path[i][:2],6]
                row['supports']['ball']=[left,right]
                row['flight3d']=dict(z=path[i][2],gravity=model['gravity'],anchors=[left,right])
            if t<launch['landing']:
                row['flight3d']['samples']=path[i+1:i+5]
                if 'motion30' in row:row['motion30']=[p for p in row['motion30'] if p[0]!=22]
        stats['impact']+=1
