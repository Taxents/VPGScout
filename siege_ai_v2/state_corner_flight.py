"""Calibrate corners from the goal line, touchline and penalty area.

The image is rectified around the upper left corner. Infer camera tilt
from two known horizontal lines while both are visible, and keep it through
the delivery. Coordinates and residuals are in metres.
"""
import numpy as np
from .state_geometry import METRES,ORIGIN
from .replay_motion import distance

def box(lines):
    if not lines:return
    goal=[];edge=[];touch=[];area=[]
    for x,y,r,b in lines:
        if abs(b-y)>155:
            m=(r-x)/(b-y)
            u=x+m*(130-y)
            if -.42<m<-.13 and 160<u<375:goal.append([m,u])
            if .055<m<.32 and 510<u<700:edge.append([m,u])
        if abs(b-y)<=2 and r-x>=250:
            if 40<=y<=95 and r>=665:touch.append((y+b)/2)
            if 90<=y<=180 and 525<=r<=665:area.append((y+b)/2)
    if not goal or not edge or not area:return
    m,l=np.median(goal,axis=0);n,r=np.median(edge,axis=0)
    yb=np.median(area)
    if not (.37<n-m<.50 and 305<r-l<370):return
    ends=[u for x,y,u,v in lines if abs(y-yb)<3 and abs(v-y)<=2]
    if not ends or abs(r+n*(yb-130)-max(ends))>12:return
    return [float(v) for v in (m,l,n,r,yb,np.median(touch) if touch else -1)]

def project(params,sine,pixel):
    m,l,n,r,yb,yt=params
    w=lambda v:r-l+(n-m)*(v-130)
    h=16.5*np.sqrt(1-sine**2)/(n-m)
    cx=-m*16.5/(n-m)
    # Separate the optical axis intersection from the camera centre.
    # Inverting perspective must send the box edge to 13.84 and touchline to 0.
    y0=13.84+16.5*(270-yb)/(sine*w(yb))
    cy=y0+h*np.sqrt(1-sine**2)/sine
    x,y=pixel
    return np.array([(x-l-m*(y-130))*16.5/w(y),y0+16.5*(y-270)/(sine*w(y))]),np.array([cx,cy,h])

def tilt(p):
    m,l,n,r,yb,yt=p
    w=lambda v:r-l+(n-m)*(v-130)
    return 16.5*(yb-yt)*w(270)/(13.84*w(yt)*w(yb))

def fit(rays,targets,release):
    ts=np.array([p[0] for p in rays]);tau=(ts-release)/6
    g=np.array([p[1:3] for p in rays]);centres=np.array([p[3:6] for p in rays])
    rt=np.array([(t-release)/6 for t,x,y in targets])
    def design(t):
        A=np.zeros((len(t),2,8))
        A[:,0,:3]=A[:,1,3:6]=np.c_[np.ones(len(t)),t,.5*t*t]
        return A
    R=design(rt)
    D=design(tau)
    H=np.c_[tau,-.5*tau**2]
    D[:,:,6:]=-(centres[:,:2]-g)[:,:,None]/centres[:,2:,None]*H[:,None]
    target=np.array([p[1:3] for p in targets])
    prior=np.diag([1.5,0,.13,1.3,0,.18,0,.29])
    A=np.vstack([D.reshape(-1,8),R.reshape(-1,8),prior])
    # The rectified stationary peaks fall close to both painted lines.
    y=np.r_[g.ravel(),target.ravel(),prior@np.array([.35,0,0,.25,0,-1.,0,9.8])]
    coef=np.linalg.lstsq(A,y,rcond=None)[0]
    z=H@coef[6:]
    residual=np.linalg.norm(D@coef-g,axis=1)
    radar_err=np.linalg.norm(R@coef-target,axis=1)
    return design(tau)@coef,z,coef,residual.max(),radar_err.max()


def observations(rows,first,end):
    hits=[]
    for t in range(first,end):
        row=rows[t*5+2]
        p=box(row[4])
        if p is None:continue
        # Reject the streamer overlay and the stand above the field.
        peaks=[q for q in row[1] if q[2]>=.55 and 140<=q[0]<=500 and 40<=q[1]<=230]
        if not peaks:continue
        hit=max(peaks,key=lambda q:q[2])
        hits.append([t,p,hit])
    return hits


def delivery(hits,readings):
    # The first moving ball follows the last stationary peak by the flag.
    tilts=[tilt(p) for t,p,q in hits if p[-1]>0 and .30<tilt(p)<.46]
    if len(tilts)<3:return
    sine=float(np.median(tilts))
    run=[]
    for t,p,peak in hits:
        g,c=project(p,sine,peak[:2])
        if not (29<c[2]<43 and 85<c[1]<145):continue
        ray=[t,*g.tolist(),*c.tolist()]
        if run and (t!=run[-1][0]+1 or g[1]<run[-1][2]-1.25 or
                    np.linalg.norm(g-run[-1][1:3])>7):
            if len(run)>=6 and run[-1][2]>12:break
            run=[]
        if g[0]<.75 and -.6<=g[1]<3.2:run=[ray]
        elif run:run.append(ray)
    if len(run)<6 or len(run)>14 or run[-1][2]<12:return
    release=run[0][0]
    if any(v[0]!=release+i for i,v in enumerate(run)):return
    targets=[[t,*((np.array(p[:2])-ORIGIN)*METRES).tolist()] for t,p in readings
             if release+3<=t<=run[-1][0]+1 and p[2]>=210 and 12<=p[0]<=36 and 40<=p[1]<=85]
    if not targets or len(set(p[0] for p in targets))!=len(targets):return
    if not any(t==run[-1][0] or t==run[-1][0]+1 for t,x,y in targets):return
    path,z,coef,e,r=fit(run,targets,release)
    if not (e<.95 and r<1.25 and 5<=coef[-1]<=15 and 2<z.max()<11 and z.min()>=-.05):return
    if np.linalg.norm(np.diff(path,axis=0),axis=1).max()>6.2:return
    if np.any(np.diff(path[:,1])<=0) or np.any(path[:,0]<-.5) or np.any(path[:,0]>16.5):return
    if abs(coef[2])>14 or abs(coef[5])>12:return
    return release,(path/METRES+ORIGIN).round(3).tolist(),z,coef[-1],float(e),float(r)


def recover(fs,rows,peaks,stats):
    if peaks is None:return
    for f in fs:
        info=f.get('fade',{}).get('proof')
        if not info:continue
        a,b=info['span']
        left=[t for t in range(a,b) if fs[t]['ball'][2]==1 and distance(fs[t]['ball'],[14,11])<2.5]
        if len(left)<10:continue
        last=max(left)
        if b-last<4:continue
        end=min(b+5,len(rows)//5)
        if not all(fs[t]['live'] for t in range(last,end)):continue
        hits=observations(rows,max(a,last-2),end)
        readings=[[t,[int(p[0]),int(p[1]),int(p[4])]] for t in range(last,end) for p in peaks[t] if p[4]>=210]
        solution=delivery(hits,readings)
        if solution is None:continue
        release,path,z,gravity,e,r=solution
        stop=release+len(path)
        if not last<=release<last+15 or stop>=len(fs):continue
        if any(fs[t].get('flight3d') or fs[t].get('stop') or fs[t].get('reconstruction',{}).get('22')
               or '22' in fs[t].get('two_sided',{}) for t in range(last+1,stop)):continue
        if any(fs[t]['cut'] and t!=b for t in range(last+1,stop)):continue
        if any(fs[t]['ball'][2] not in (1,6,7) for t in range(last+1,stop)):continue
        proposed={t:fs[last]['ball'][:2] if t<release else path[t-release]
                  for t in range(last+1,stop) if fs[t]['ball'][2]!=1}
        if not proposed or not fs[stop]['live']:continue
        route=[proposed.get(t,fs[t]['ball'][:2]) for t in range(last,stop+1)]
        if any(distance(p,q)>7.3 for p,q in zip(route,route[1:])):continue
        proof=dict(hits=hits,readings=readings,last=last,release=release,end=b,
                   ray_error=round(e,4),radar_error=round(r,4))
        fs[last]['corner_flight']=proof
        if info.get('transition')=='corner':info['kick']=release-a+1
        for t in range(last+1,stop):
            row=fs[t]
            if t>=release:
                row['flight3d']=dict(z=round(float(z[t-release]),2),gravity=round(float(gravity),3),
                                     anchors=[last],corner=True)
            if t not in proposed:continue
            row.setdefault('reconstruction',{})['22']=dict(method='corner_flight',anchors=[[last,22]],
                                                            previous=row['ball'][:3])
            row['ball']=[*proposed[t],6]
            row['supports']['ball']=[last]
            for u in (t-1,t):
                if fs[u].get('motion30'):fs[u]['motion30']=[p for p in fs[u]['motion30'] if p[0]!=22]
            stats['corner_ball']+=1
        stats['corner_flights']+=1
