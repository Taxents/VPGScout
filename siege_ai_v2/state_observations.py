"""Independently verify kit, radar orientation, pitch fit and peer timing.

Candidate arrays use metres and columns x,y,side,sigma,source,support.
The sensor registry is built before trajectory prediction.
"""
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .state_geometry import METRES,ORIGIN,subpose,pose
from .state_graph import SIDES


def compatible_shirts(colours,kits):
    """Reject third colours even if their brightness resembles a dark kit.

    Compare signed channel differences against both broadcast kit prototypes.
    Green spill from turf can raise green independently of shirt colour.
    """
    x=np.asarray(colours,float).reshape(-1,3)
    k=np.asarray(kits,float).reshape(2,3)
    distance=cdist(x,k)
    selected=k[distance.argmin(1)]
    # A red or blue excess relative to green, outside both kit ranges,
    # needs a second disagreement with the assigned shirt's chroma.
    contrasts=x[:,[0,2]]-x[:,1:2]
    envelope=(k[:,[0,2]]-k[:,1:2]).max(0)
    unusual=((envelope<5)&(contrasts>12)).any(1)
    return ~(unusual & (np.ptp(x-selected,axis=1)>35))


def pairs(dist,gate):
    if not dist.size:return []
    ii,jj=linear_sum_assignment(np.where(dist<=gate,dist,1e4))
    return [(int(i),int(j)) for i,j in zip(ii,jj) if dist[i,j]<=gate]


def cluster(rows,gate):
    # One vote per subframe and per cluster, preventing an overlap from
    # counting as persistence. Keep the centre of the temporal window.
    groups=[]
    for row in rows:
        if not len(row):continue
        matched=set()
        if groups:
            c=cdist([g[-1][:2] for g in groups],row[:,:2])
            c+=np.array([[10 if g[-1][2]!=p[2] else 0 for p in row] for g in groups])
            for i,j in pairs(c,gate):
                groups[i].append(row[j])
                matched.add(j)
        groups.extend([[p] for j,p in enumerate(row) if j not in matched])
    return groups


def calibrate_sensors(rows,cams,x):
    colours=[[],[]]
    evidence=np.zeros((2,2))
    for t in range(0,len(rows)//5,4):
        i=5*t+2
        dots=np.asarray(rows[i][2]).reshape(-1,5)
        bodies=np.asarray(rows[i-i%2][3]).reshape(-1,7)
        for side in range(2):
            xy=x[t,side*11:side*11+11]
            xy=xy[np.isfinite(xy[:,0])]
            if not len(xy):continue
            for k in (0,1):
                radar=(dots[dots[:,k+2]>=210,:2]-ORIGIN)*METRES
                evidence[side,k]+=len(pairs(cdist(xy,radar),1.5))
            if t not in cams or not len(bodies):continue
            for j,k in pairs(cdist(xy,cams[t].ground(bodies[:,:2])),1.05):
                if bodies[k,3]>.65:colours[side].append(bodies[k,4:])
    proto=None
    if min(map(len,colours))>=40:
        centres=np.array([np.median(c,axis=0) for c in colours])
        if np.linalg.norm(centres[0]-centres[1])>=45:proto=centres
    assignment=evidence.argmax(axis=1)
    radar=None
    if assignment[0]!=assignment[1] and np.all(evidence.max(axis=1)>np.maximum(50,3*evidence.min(axis=1))):
        radar=assignment
    return proto,radar,evidence


def sensors(t,fs,rows,cams,proto,radar,x):
    radar_rows=[];body_rows=[];balls=[]
    for j in range(-2,3):
        i=5*t+2+j
        _,_,dots,bodies,_=rows[i]
        dots=np.asarray(dots).reshape(-1,5)
        point=(dots[:,:2]-ORIGIN)*METRES
        q=dots[:,2:4].max(axis=1)
        valid=(q>=185)&(point[:,0]>-.4)&(point[:,0]<105.4)&(point[:,1]>-.4)&(point[:,1]<68.4)
        if radar is None:
            team=np.full(len(q),-1)
        else:
            team=radar[dots[:,2:4].argmax(axis=1)]
        radar_rows.append(np.column_stack([point,team,q])[valid])
        balls.append(np.column_stack([point,np.full(len(q),-1),dots[:,4]])[dots[:,4]>=175])
        if bodies and proto is not None and (cam:=subpose(cams,fs,t,j)):
            body=np.asarray(bodies)
            uv=body[:,:2]
            colours=cdist(body[:,4:],proto)
            ids=colours.argmin(axis=1)
            xy=cam.ground(uv)
            valid=((np.abs(colours[:,0]-colours[:,1])>32)&(body[:,3]>=.52)&
                   (colours.min(axis=1)<.7*np.linalg.norm(proto[0]-proto[1]))&
                   (xy[:,0]>-.5)&(xy[:,0]<105.5)&(xy[:,1]>-.5)&(xy[:,1]<68.5))
            body_rows.append(np.column_stack([xy,ids,body[:,3]])[valid])
    readings=[]
    # Reserve the calibrated pitch reading first. A coincident HUD dot
    # must not displace it, especially when a player turns.
    for kind,sequence,minimum in [(4,body_rows,2),(1,radar_rows,3)]:
        candidates=[]
        for g in cluster(sequence,1.35):
            if len(g)<minimum:continue
            p=np.median(g,axis=0)
            if p[3]<(205 if kind==1 else .63):continue
            sigma=.65 if kind==1 else .35+cams[t].sigma
            candidates.append([*p[:3],sigma,kind,len(g)])
        if not candidates:continue
        p=np.array(candidates)
        known=x[t,:22]
        ids=np.where(np.isfinite(known[:,0]))[0]
        if len(ids)<4:continue
        c=cdist(known[ids],p[:,:2])
        hits=pairs(c,1.8)
        if len(hits)<(6 if kind==1 else 4):continue
        if sum(p[j,2]>=0 and p[j,2]!=ids[i]//11 for i,j in hits)>len(hits)*.25:continue
        # Reserve even ambiguous detections within a metre of an existing body.
        used={j for _,j in hits}
        for j,q in enumerate(p):
            if j in used or c[:,j].min()<1.25:continue
            if any(np.linalg.norm(q[:2]-a[:2])<1.3 for a in readings):continue
            readings.append(q)
    ball=[]
    for g in cluster(balls,2.1):
        if len(g)>=3 and np.median(g,axis=0)[3]>=205:
            ball.append(np.median(g,axis=0)[:2])
    return np.array(readings).reshape(-1,6),ball


def peer_views(data,fs,x):
    # Local time refinement with moving constellations. Require a clear
    # minimum compared with adjacent offsets before changing the clock.
    if not data:return {},{}
    from .second_camera import bound
    from .pitch_first import solve
    secondary=bound(data,dict(id=data['mid'],vod=data['primary'],start=data['start'],frames=fs))
    groups,ball,fits,_,_=solve(secondary)
    bytime={}
    for t in range(len(fs)):
        if not secondary.live[t]:continue
        bytime[t]=[np.array([p[1:3] for p in groups[s][t] if p[3] in (1,4)]).reshape(-1,2)
                   for s in (0,1)]
    align={};rays={}
    for start in range(0,len(fs),36):
        wins=range(start,min(start+36,len(fs)))
        scores=np.zeros(7)
        for t in wins:
            if t not in bytime:continue
            for s in (0,1):
                target=x[t,11*s:11*s+11]
                target=target[np.isfinite(target[:,0])]
                if len(target)<3:continue
                for j,u in enumerate(range(t-3,t+4)):
                    if u not in bytime:continue
                    delta=cdist(target,(bytime[u][s]-ORIGIN)*METRES)
                    for a,b in pairs(delta,1.75):scores[j]+=1-delta[a,b]/2
        best=int(scores.argmax())
        if scores[best]<36:continue
        off=best-3 if scores[best]>scores[3]*1.12 and scores[best]>np.partition(scores,-2)[-2]*1.05 else 0
        if scores[3+off]<36:continue
        for t in wins:
            u=t+off
            if u not in bytime or t not in bytime or any(k in secondary.cuts or fs[k]['cut']
                for k in range(min(t,u)+1,max(t,u)+1)):continue
            align[t]=(u,bytime[u],secondary.radar_ball[u])
            if u in fits and fits[u][2]>=6 and secondary.camera_ball[u] and secondary.camera_ball[u][2]>.75:
                if (cam:=pose(secondary.model,fits[u])):rays[t]=(cam,secondary.camera_ball[u][:2])
    return align,rays
