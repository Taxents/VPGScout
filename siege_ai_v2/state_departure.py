"""Fit an outgoing loft when radar becomes readable after camera peaks."""
import numpy as np
from .state_geometry import ORIGIN,METRES
from .replay_motion import distance,between

def flight_fit(rays,radar):
    if len(rays)<5 or len(radar)<4:return
    t0=rays[0][0]
    tau=(np.array([r[0] for r in rays])-t0)/6
    rt=(np.array([r[0] for r in radar])-t0)/6
    ground=np.array([r[1:3] for r in rays]); centres=np.array([r[3:6] for r in rays])
    direction=(centres[:,:2]-ground)/centres[:,2:]
    def design(t):
        A=np.zeros((len(t),2,7))
        A[:,0,0]=A[:,1,2]=1
        A[:,0,1]=A[:,1,3]=t
        return A
    R=design(rt)
    D=design(tau)
    H=np.c_[np.ones(len(tau)),tau,-.5*tau**2]
    D[:,:,4:]=-direction[:,:,None]*H[:,None]
    target=np.array([p[1:3] for p in radar])
    A=np.vstack([D.reshape(-1,7),R.reshape(-1,7),[0,0,0,0,0,0,.32]])
    y=np.r_[ground.ravel(),target.ravel(),.32*8.5]
    coef=np.linalg.lstsq(A,y,rcond=None)[0]
    z=H@coef[4:]
    residual=np.linalg.norm(D@coef-ground,axis=1)
    radar_err=np.linalg.norm(R@coef-target,axis=1)
    return design(tau)@coef,z,coef[-1],residual.max(),radar_err.max()


def estimate(fs,rays,contact,anchors):
    # The last measured position can precede release by a couple of frames.
    # Treat its time as uncertain and test the possible release times.
    start=rays[0][0]
    if not 1<=start-contact<=5 or len(anchors)!=3:return
    loc=(np.array(fs[contact]['ball'][:2])-ORIGIN)*METRES
    radar=[[t,*((np.array(fs[t]['ball'][:2])-ORIGIN)*METRES)] for t in anchors]
    choices=[]
    for release in range(contact,min(start,contact+3)):
        path,z,g,e,r=flight_fit(rays,[[release,*loc],*radar])
        if not (4<=g<=15 and z.min()>=-.3 and 2<z.max()<16 and e<1 and r<1.35):continue
        if not np.all(np.diff(z)>0) or np.linalg.norm(path[1]-path[0])>6.8:continue
        if (path<[-1,-1]).any() or (path>[106,69]).any():continue
        # Reject a delay that would imply a high ball before takeoff.
        dt=(start-release)/6
        launch=z[0]-dt*(6*(z[1]-z[0])+g/12)-.5*g*dt**2
        if not -1.65<=launch<=1.65:continue
        choices.append((e+r+.2*abs(launch),release,path,z,g))
    if choices:return min(choices,key=lambda p:p[0])


def recover(fs,rows,cams,stats):
    for a,f in enumerate(fs):
        if 'proof' not in f.get('fade',{}):continue
        if f['fade']['span'][1]<a+3 or not all(v['ball'][2]==1 for v in fs[a:a+3]):continue
        if any(v.get('stop') for v in fs[a:a+3]):continue
        rays=[]
        for t in range(a-1,max(0,a-13),-1):
            if (t not in cams or fs[t]['ball'][2]!=7 or fs[t].get('flight3d')
                or fs[t]['cut'] or fs[t].get('stop')):break
            peaks=[p for p in rows[5*t+2][1] if p[2]>=.88 and 20<p[0]<940 and 52<p[1]<414
                   and not (p[0]>708 and p[1]<120)]
            if rays:
                peaks=[p for p in peaks if distance(cams[t].ground(p[:2])/METRES,np.array(rays[-1][1:3])/METRES)<13]
            if not peaks:break
            p=max(peaks,key=lambda p:p[2])
            rays.append([t,*cams[t].ground(p[:2]).round(6).tolist(),*cams[t].centre.round(6).tolist(),p[2]])
        if len(rays)<5:continue
        rays.reverse()
        start=rays[0][0]
        contact=start-1
        while contact>=start-5 and contact>0 and fs[contact]['live'] and fs[contact]['ball'][2]==6:
            contact-=1
        if contact<=0 or not fs[contact]['live'] or fs[contact]['ball'][2] not in (1,4):continue
        if any(v['cut'] or v.get('stop') or v.get('flight3d') for v in fs[contact+1:a]):continue
        if not fs[contact-1]['live'] or fs[contact]['cut'] or fs[contact-1]['ball'][2] not in (1,4):continue
        if distance(fs[contact]['ball'],fs[contact-1]['ball'])>1.5:continue
        anchors=list(range(a,a+3))
        fit=estimate(fs,rays,contact,anchors)
        if fit is None:continue
        _,release,path,z,g=fit
        xy=(path/METRES+ORIGIN).round(3).tolist()
        proposal={t:p for t,p in enumerate(xy,start)}
        if any(distance(fs[t]['ball'],p)>3 for t,p in proposal.items()):continue
        # Reconnect forecast-only positions after the inferred release.
        if any(fs[t].get('reconstruction',{}).get('22') or fs[t].get('two_sided',{}).get('22')
               or fs[t]['ball'][2]!=6 for t in range(release+1,start)):continue
        for t in range(release+1,start):
            proposal[t]=between(fs[release]['ball'][:2],xy[0],(t-release)/(start-release))
        def changes(values):
            p=np.array([values.get(t,fs[t]['ball'][:2]) for t in range(release-1,a+2)])*METRES
            v=np.diff(p,axis=0)
            dv=np.linalg.norm(np.diff(v,axis=0),axis=1)
            return np.array([dv.max(),dv.sum()]),np.linalg.norm(v,axis=1).max()
        old,_=changes({})
        new,speed=changes(proposal)
        if speed>7.3 or np.any(new>old+.01):continue
        for t,p in proposal.items():
            f=fs[t]
            meta=dict(method='departure',anchors=[[k,22] for k in [contact,*anchors]],
                      rays=rays,release=release,previous=f['ball'][:3])
            f.setdefault('reconstruction',{})['22']=meta
            f['supports']['ball']=[contact,*anchors]
            f['ball']=[*p,6]
            if t>=start:
                f['flight3d']=dict(z=round(max(0.,float(z[t-start])),2),gravity=round(float(g),3),anchors=anchors)
            for u in (t-1,t):
                if fs[u].get('motion30'):fs[u]['motion30']=[r for r in fs[u]['motion30'] if r[0]!=22]
            stats['departure']+=1
