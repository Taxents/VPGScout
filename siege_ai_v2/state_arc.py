"""Fit one continuous flight jointly to image rays and measured radar footprints.

Coordinates are metres, camera time is seconds. An affine ground path and a
quadratic height give two linear equations per observed ray. Only camera and
radar measurements can enter the fit.
"""
import numpy as np
from .state_geometry import ORIGIN,METRES
from .continuous_replay import shots


def fit(times,ground,centres,footprints):
    tau=(np.asarray(times)-times[0])/6
    m=len(times)
    basis=np.c_[np.ones(m),tau]
    height=np.c_[basis,-.5*tau**2]
    direction=(centres[:,:2]-ground)/centres[:,2:]
    radar=np.isfinite(footprints[:,0])
    if radar.sum()<3 or np.ptp(tau[radar])<.32:return
    # The height columns have opposite sign to the horizontal equations.
    design=np.zeros((m,2,7))
    design[:,0,:2]=design[:,1,2:4]=basis
    xy=design.copy()
    design[:,:,4:]=-direction[:,:,None]*height[:,None]
    A=np.vstack([design.reshape(-1,7),xy[radar].reshape(-1,7)*1.5,
                 [0,0,0,0,0,0,.24]])
    y=np.r_[ground.ravel(),footprints[radar].ravel()*1.5,8.5*.24]
    coef=np.linalg.lstsq(A,y,rcond=None)[0]
    h=height@coef[4:]
    path=xy@coef
    error=np.linalg.norm(design@coef-ground,axis=1)
    residual=np.linalg.norm(path[radar]-footprints[radar],axis=1)
    if not 3.5<=coef[-1]<=16 or h.min()<-.45 or h.max()>16 or h.max()<1.45:return
    if np.linalg.norm(coef[[1,3]])>41 or np.linalg.norm(path[0]-path[-1])<4:return
    if error.max()>1.55 or np.median(error)>.66 or residual.max()>1.45:return
    if (path<[-1,-1]).any() or (path>[106,69]).any():return
    return path,h,float(coef[-1]),float(np.mean(error)),float(np.max(residual))


def windows(fs,raw,cams):
    for lo,hi in shots(fs,True):
        run=[]
        for t in range(lo,hi+1):
            values=raw.get(t*5+2,())
            if t==hi or t not in cams or not len(values) or fs[t].get('goal_region') or fs[t].get('paired_ground'):
                peak=None
            else:
                peak=max(values,key=lambda v:v[2])
                if peak[2]<.78:peak=None
            if peak is None or run and np.linalg.norm(run[-1][1]-peak[:2])>7.5:
                if len(run)>=6:yield run
                run=[]
            if peak is not None:run.append((t,peak[:2],cams[t].centre,peak[2]))


def fits(fs,raw,cams):
    for run in windows(fs,raw,cams):
        times=np.array([p[0] for p in run])
        grounds=np.array([p[1] for p in run])
        centres=np.array([p[2] for p in run])
        feet=np.array([(np.asarray(fs[t]['ball'][:2])-ORIGIN)*METRES if fs[t]['ball'][2]==1
                       else [np.nan,np.nan] for t in times])
        for i in range(len(run)-5):
            for j in range(min(i+20,len(run)),i+5,-1):
                radar=np.isfinite(feet[i:j,0])
                if radar.sum()<3:break
                if max(np.diff(np.r_[-1,np.flatnonzero(radar),j-i]))>10:continue
                trial=fit(times[i:j],grounds[i:j],centres[i:j],feet[i:j])
                if trial is None:continue
                path,h,g,e,r=trial
                anchors=times[i:j][radar].tolist()
                yield (j-i-e-r*.25,run[i:j],path,h,g,anchors,e,r)
                break


def seam(fs,a,b,proposals):
    """Regularize a flight boundary when the contact lies outside the fit.

    Only the outer two estimates may move. Minimize acceleration subject to
    the radar anchors and adjacent observations remaining fixed.
    """
    lo=a-int(a>0 and not fs[a]['cut'] and fs[a-1]['live'])
    hi=b+1+int(b+1<len(fs) and not fs[b+1]['cut'] and fs[b+1]['live'])
    path=np.array([proposals.get(t,fs[t]['ball'][:2]) for t in range(lo,hi)])*METRES
    free=[t-lo for t in (a,a+1,b-1,b) if t in proposals]
    if not free:return {}
    acc=np.diff(np.eye(len(path)),n=2,axis=0)
    if np.linalg.norm(acc@path,axis=1).max()<3:return {}
    A=acc[:,free]
    step=np.linalg.solve(A.T@A+np.eye(len(free))*1.6,-A.T@(acc@path))
    result={}
    for i,delta in zip(free,step):
        bound=delta*min(1.,2.2/max(.001,np.linalg.norm(delta)))
        result[i+lo]=((path[i]+bound)/METRES).round(3).tolist()
    return result


def recover(fs,raw,cams,stats):
    from .replay_motion import distance
    used=set()
    # A direct camera point used elsewhere as an anchor cannot be moved in
    # isolation. Those dependencies require a fresh solve of the other path.
    protected={v for f in fs if f['live'] for v in f.get('supports',{}).get('ball',[])}
    for _,run,path,h,g,anchors,e,r in sorted(fits(fs,raw,cams),key=lambda p:-p[0]):
        a,b=run[0][0],run[-1][0]
        if any(t in used for t in range(a,b+1)):continue
        if any(f.get('kick_view') or f.get('restart') or f.get('cross_flight') or
               f.get('goal_region') or f.get('paired_ground') or '22' in f.get('reconstruction',{})
               for f in fs[a:b+1]):continue
        coords=np.array([fs[t]['ball'][:2] for t in anchors])
        proposals={}
        # Use the bracketing HUD readings for horizontal position if present.
        # Beyond them, use the fitted trajectory only on measured image rays.
        for t in range(a,b+1):
            p=fs[t]['ball']
            if p[2] not in (2,4) or t in protected:continue
            if '22' in fs[t].get('two_sided',{}):continue
            if anchors[0]<t<anchors[-1]:
                xy=np.array([np.interp(t,anchors,c) for c in coords.T])
            else:xy=path[t-a]/METRES+ORIGIN
            if distance(p,xy)<.3:continue
            proposals[t]=xy.round(3).tolist()
        if not any(fs[t]['ball'][2]==4 and distance(fs[t]['ball'],q)>1.35 for t,q in proposals.items()):continue
        edge=seam(fs,a,b,proposals)
        proposals.update(edge)
        if any(distance(xy,proposals.get(u,fs[u]['ball']))>7.35 for t,xy in proposals.items()
               for u in (t-1,t+1) if 0<=u<len(fs) and fs[u]['live'] and not fs[max(u,t)]['cut']):continue
        # Reject a fit that worsens an entry or exit turn materially.
        def roughness(points):
            return sum(np.linalg.norm(np.diff(np.array(points)*METRES,n=2,axis=0),axis=1))
        lo=a-int(a>0 and not fs[a]['cut'] and fs[a-1]['live'])
        hi=b+1+int(b+1<len(fs) and not fs[b+1]['cut'] and fs[b+1]['live'])
        before=[fs[t]['ball'][:2] for t in range(lo,hi)]
        after=[proposals.get(t,fs[t]['ball'][:2]) for t in range(lo,hi)]
        if roughness(after)>.95*roughness(before):continue
        def worst(points):
            return np.linalg.norm(np.diff(np.array(points)*METRES,n=2,axis=0),axis=1).max()
        if worst(after)>worst(before)+.002:continue
        rays=[[t,*ground.round(6).tolist(),*centre.round(6).tolist(),round(float(q),5)]
              for t,ground,centre,q in run]
        # A previous fit spanning a direction change may have treated two
        # separate flights as one. Remove the unsupported overhang at a seam.
        for u,step,z in ((a-1,-1,h[0]),(b+1,1,h[-1])):
            if not 0<=u<len(fs):continue
            previous=fs[u].get('flight3d')
            if not previous or abs(previous['z']-z)<=2.05:continue
            refs=previous['anchors']
            if not any(a<=v<=b for v in refs):continue
            while 0<=u<len(fs) and fs[u].get('flight3d',{}).get('anchors')==refs and u not in used:
                fs[u].pop('flight3d')
                u+=step
        for t in range(a,b+1):
            f=fs[t]
            f['flight3d']=dict(z=round(max(0.,float(h[t-a])),2),gravity=round(g,3),
                               anchors=anchors,ray_fit=[a,b,round(e,4),round(r,4)])
            if t not in proposals:continue
            meta=dict(method='flight_fit',anchors=[[v,22] for v in anchors],previous=f['ball'][:3],rays=rays)
            if t in edge:meta['edge']=True
            f.setdefault('reconstruction',{})['22']=meta
            f.setdefault('supports',{})['ball']=anchors
            f['ball']=[*proposals[t],6]
            stats['flight_adjustments']+=1
        used.update(range(a,b+1))
        stats['ray_arcs']+=1
