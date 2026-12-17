"""Recover visible feet through changes of HUD availability. Cuts stay intact."""
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import Pose,ORIGIN,METRES,landmarks
from .state_observations import cluster
from .state_hud import follow,point


def feet(rows,t,cam,kit):
    data=[]
    for r in rows[t*5:t*5+5]:
        if not r[3]:continue
        body=np.asarray(r[3])
        colour=cdist(body[:,4:],kit)
        team=colour.argmin(1)
        keep=(np.abs(colour[:,1]-colour[:,0])>35)&(body[:,3]>.65)
        keep&=colour.min(1)<.70*np.linalg.norm(kit[0]-kit[1])
        xy=cam.ground(body[:,:2])
        keep&=(xy[:,0]>=-.5)&(xy[:,0]<=105.5)&(xy[:,1]>=-.5)&(xy[:,1]<=68.5)
        data.append(np.column_stack([xy+ORIGIN*METRES,team,body[:,3]*100])[keep])
    detections=[]
    for group in cluster(data,1.2):
        if len(group)<2:continue
        x,y,side,q=np.median(group,axis=0)
        if q>=75:detections.append([x,y,side,q,len(group)])
    return np.array(detections).reshape(-1,5)


def recover(fs,rows,cams,kit,stats):
    if kit is None:return
    valid=sorted(cams)
    for a,b in zip(valid,valid[1:]):
        if not 2<=b-a<=12 or not all(f['live'] for f in fs[a:b+1]):continue
        weak=[t for t in range(a+1,b) if any(point(fs[t],j)[2]==7 for j in range(22))]
        if not weak:continue
        left,right=cams[a],cams[b]
        if abs(left.scale-right.scale)>.002:continue
        flow=np.array([r[0] for r in rows[5*a+3:5*b+3]])
        if len(flow)!=5*(b-a) or flow[:,2].min()<75 or flow[:,3].max()>10:continue
        motion=-flow[:,:2].reshape(-1,5,2).sum(1)*METRES*left.scale/[1,left.ratio]
        residual=right.xy-left.xy-motion.sum(0)
        if np.linalg.norm(residual)>1.65:continue
        dots={};counts=[]
        for t in range(a,b+1):
            u=(t-a)/(b-a)
            xy=left.xy+motion[:t-a].sum(0)+residual*u
            cam=Pose(xy,(1-u)*left.scale+u*right.scale,left.lens,left.ratio,1.4)
            count=len(landmarks(cam,rows[t*5+2][4]))
            if count<3:break
            counts.append(count)
            dots[t]=feet(rows,t,cam,kit)
        if len(dots)!=b-a+1:continue
        registration=[a,b,round(float(np.linalg.norm(residual)),4),min(counts),int(flow[:,2].min())]
        follow(fs,dots,weak,stats,registration)
