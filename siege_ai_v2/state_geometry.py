"""Camera reconstruction for the broadcast camera with zero roll and fixed azimuth.

The old rectifier maps screen pixels to a ground intersection. This is the
corresponding pinhole camera in metres, including the vertical axis. All camera
parameters are estimates. Do not equate inferred altitude with a measurement.
"""
from dataclasses import dataclass
import math
import numpy as np
from scipy.optimize import least_squares,linear_sum_assignment
from scipy.sparse import lil_matrix
from scipy.spatial.distance import cdist
from .pitch_first import METRES
from .anonymous_projection import calibrate,rectify
from .continuous_replay import shots

CENTRE=np.array([480.,270.])
ORIGIN=np.array([14.,11.])
FIELD=np.array([105.,68.])


@dataclass
class Pose:
    xy:np.ndarray
    scale:float
    lens:float
    ratio:float
    sigma:float

    @property
    def centre(self):
        sine=self.ratio*METRES[0]/METRES[1]
        cosine=math.sqrt(1-sine*sine)
        depth=self.scale*METRES[0]*cosine/(self.lens*sine)
        return np.array([self.xy[0],self.xy[1]+depth*cosine,depth*sine])

    def ground(self,pixel):
        delta=np.asarray(pixel)-CENTRE
        return self.xy+delta*self.scale*METRES/[1,self.ratio]/(1+self.lens*delta[...,1:2])

    def at_height(self,pixel,height):
        c=self.centre
        g=self.ground(pixel)
        return g+(c[:2]-g)*np.asarray(height)[...,None]/c[2]

    def project(self,xyz):
        c=self.centre
        p=np.asarray(xyz)
        g=c[:2]+(p[...,:2]-c[:2])/(1-p[...,2:3]/c[2])
        uv=(g-self.xy)*[1,self.ratio]/(self.scale*METRES)
        return CENTRE+uv/(1-self.lens*uv[...,1:2])

    def lift(self,pixel,footprint):
        c=self.centre
        ground=self.ground(pixel)
        vec=c[:2]-ground
        height=float((footprint-ground)@vec/max(1e-6,vec@vec)*c[2])
        return height,float(np.linalg.norm(self.at_height(pixel,height)-footprint))


def triangulate(a,pa,b,pb):
    """Reject nearly parallel or inconsistent rays, including duplicate feeds."""
    centres=[a.centre,b.centre]
    basis=[]
    for view,point,c in zip((a,b),(pa,pb),centres):
        ray=np.r_[view.ground(point),0]-c
        ray/=np.linalg.norm(ray)
        basis.append(np.eye(3)-np.outer(ray,ray))
    m=sum(basis)
    if np.linalg.cond(m)>160:return
    xyz=np.linalg.solve(m,sum(k@c for k,c in zip(basis,centres)))
    if not -.3<=xyz[2]<=22 or any(np.linalg.norm(k@(xyz-c))>1.3 for k,c in zip(basis,centres)):return
    return xyz


def pose(model,fit):
    s,o,n,e=fit
    if not (.0001<model['lens']<.003 and .2<model['ratio']<.85 and s>0):return
    return Pose((np.asarray(o)-ORIGIN)*METRES,s,model['lens'],model['ratio'],
                .4+min(1.5,float(e or 0)*.35) if n>0 else (.9 if n==-1 else 1.25))


def modes(f):
    if not f['live']:return 'inactive'
    if f.get('kick_view'):return 'corner'
    if f.get('restart'):return f['restart'][0]
    if f.get('keeper_cue'):return 'goalkeeper'
    if f.get('touchline'):return 'touchline'
    if f.get('goal_area'):return 'goal area'
    if f.get('stop'):return 'restart'
    if f.get('transform'):return 'wide'
    return 'unregistered'


def landmarks(cam,segments):
    # Assign only extended lines close to a template and parallel to its axis.
    result=[]
    if not segments:return result
    for seg in segments:
        uv=np.reshape(seg,(2,2))
        xy=cam.ground(uv)
        axis=int(np.argmin(abs(xy[0]-xy[1])))
        if abs(xy[0,axis]-xy[1,axis])>.65 or abs(xy[0,1-axis]-xy[1,1-axis])<5:continue
        centre=xy.mean(axis=0)
        if axis==0:
            refs=[0,52.5,105]
            if abs(centre[1]-34)<21:refs.extend([16.5,88.5])
            if abs(centre[1]-34)<10:refs.extend([5.5,99.5])
        else:
            refs=[0,68]
            if abs(centre[0]-52.5)>35:refs.extend([13.84,54.16])
            if abs(centre[0]-52.5)>46:refs.extend([24.84,43.16])
        target=min(refs,key=lambda x:abs(x-centre[axis]))
        if abs(target-centre[axis])<1.6 and all(k!=axis or v!=target for k,v,_ in result):
            result.append((axis,target,centre[axis]-cam.xy[axis]))
    return result


def refine_window(cams,lines,flows):
    # Robust sparse bundle adjustment over pan, zoom, pitch lines and image motion.
    n=len(cams)
    seed=np.array([[*c.xy,400*c.scale] for c in cams])
    constraints=[]
    def add(indices,weights,target,sigma):
        constraints.append((indices,np.array(weights)/sigma,target/sigma))
    for j,c in enumerate(cams):
        for k in range(3):add([3*j+k],[1],seed[j,k],c.sigma if k<2 else c.sigma*.75)
        for axis,target,rel in landmarks(c,lines[j]):
            add([3*j+axis,3*j+2],[1,rel/seed[j,2]],target,.38)
        if not j:continue
        flow=flows[j]
        if flow is None or np.linalg.norm(seed[j]-seed[j-1])>5:continue
        for k in range(3):
            add([3*j+k,3*j+k-3],[1,-1],flow[k] if k<2 else 0,.48 if k<2 else .65)
            if j>1 and flows[j-1] is not None:
                add([3*j+k,3*j+k-3,3*j+k-6],[1,-2,1],0,.43)
    mat=lil_matrix((len(constraints),3*n))
    for r,(idx,w,_) in enumerate(constraints):
        mat.rows[r]=idx
        mat.data[r]=list(w)
    mat=mat.tocsr()
    y=np.array([c[2] for c in constraints])
    sol=least_squares(lambda x:mat@x-y,seed.ravel(),jac=lambda x:mat.copy(),loss='soft_l1',
                      max_nfev=8).x.reshape(n,3)
    for c,v,x in zip(cams,sol,seed):
        if np.linalg.norm(v[:2]-x[:2])<=1.4 and abs(v[2]-x[2])<1.4:
            c.xy=v[:2].copy()
            c.scale=float(v[2]/400)


def reconstruct(d,rows):
    fs=d['frames']
    model=d['projection_model']
    cams={}
    lines={}
    moves={}
    for t,f in enumerate(fs):
        if not f['live'] or 5*t+2>=len(rows):continue
        idx=5*t+2
        lines[t]=rows[idx][4]
        m=rows[idx-4:idx+1]
        if len(m)==5 and all(x[0][2]>=35 and x[0][3]<19 for x in m):
            shift=np.sum([x[0][:2] for x in m],axis=0)
            moves[t]=-shift*METRES*model['scale']/[1,model['ratio']]
        fit=f.get('transform')
        if not fit and not f.get('kick_view'):
            # Independent alignment against direct readings, never display guides.
            dots=[p[1:3] for key in ('team','other') for p in f[key] if p[3] in (1,3)]
            feet=[p[:2] for p in rows[idx-idx%2][3] or [] if p[3]>.56]
            if 8<=len(feet)<=24 and len(dots)>=8:
                a=calibrate(np.array(feet),np.array(dots),model['lens'],model['ratio'],model['scale'],max_points=24)
                if a and a['n']>=8 and a['mean']<1:
                    fit=[a['scale'],a['origin'],a['n'],a['mean']]
        if fit and (c:=pose(model,fit)) is not None:cams[t]=c
    for lo,hi in shots(fs):
        # Optical transfer only where both independently calibrated endpoints agree.
        valid=[i for i in range(lo,hi) if i in cams]
        for a,b in zip(valid,valid[1:]):
            if b-a<2 or b-a>25 or any(i not in moves for i in range(a+1,b+1)):continue
            delta=cams[b].xy-cams[a].xy-sum(moves[i] for i in range(a+1,b+1))
            if np.linalg.norm(delta)>2.5 or abs(cams[a].scale-cams[b].scale)>.008:continue
            for i in range(a+1,b):
                u=(i-a)/(b-a)
                cams[i]=Pose(cams[i-1].xy+moves[i]+delta/(b-a),
                             (1-u)*cams[a].scale+u*cams[b].scale,model['lens'],model['ratio'],1.6)
        start=lo
        while start<hi:
            if start not in cams:start+=1;continue
            end=start+1
            while end<hi and end<start+60 and end in cams:end+=1
            ticks=range(start,end)
            if end-start>=3:refine_window([cams[i] for i in ticks],[lines[i] for i in ticks],[moves.get(i) for i in ticks])
            start=end
    return cams


def subpose(cams,frames,t,j):
    # Pixel time j is relative to the centre of the 6 Hz integration interval.
    a=cams.get(t)
    v=t+(1 if j>0 else -1)
    if a is None or j==0 or v not in cams or frames[max(t,v)]['cut']:return a
    b=cams[v]
    u=abs(j)/5
    return Pose(a.xy*(1-u)+b.xy*u,a.scale*(1-u)+b.scale*u,a.lens,a.ratio,max(a.sigma,b.sigma))
