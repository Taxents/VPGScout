"""Independent, disputed detections at the end of one measured trajectory.

This stage runs after association and smoothing. The current frame must carry
a real marker, and other markers must agree with the moving camera bodies
at this exact time. Only empty cells are eligible. No result can seed any
other measurement, estimate, camera, ball or identity decision here.
"""
from __future__ import annotations

import numpy as np

from .ball import ground
from .ball_flight import project
from .registration import trusted_radar
from .shot_edges import _boundaries
from .timeline import ABSENT, CAMERA, RADAR, ORIGIN, SCALE


def _distance(a,b):
    return np.sqrt(np.square(a[:,None,0]-b[:,:,0])+np.square(a[:,None,1]-b[:,:,1]))


def _uncontested(track):
    return ((track.disputes[:,None]>>np.arange(22,dtype=np.uint32))&1)==0


def _measured(track,obs,appearance,cut,glyphs):
    """Match original exposures and require the proper sensor priority."""
    live=track.live&~cut&~np.r_[cut[1:],True]
    for first,_,last in track.meta.get("formation_resets",()):
        live[first:last]=False
    x,y,_,q=glyphs.transpose(2,0,1)
    t,k=np.nonzero((q>=132)&(x>=13)&(x<=210)&(y>=11)&(y<=116)&live[:,None])
    existing=track.supported[:,:22]
    clear=_uncontested(track)
    direct=track.direct[:,:22]&clear
    points=(glyphs[:,:,:2].astype(float)-ORIGIN)*SCALE
    xy=points[t,k]
    side=glyphs[t,k,2]
    selected=np.zeros(len(t),bool)
    match=np.zeros(len(t),bool)
    viewed=np.zeros(len(t),bool)
    motion=np.zeros(len(t),bool)
    votes=np.zeros((len(t),2),np.float32)
    group=np.cumsum(cut)
    camera=track.pose()
    label=None
    if len(t) and appearance is not None:
        feet=ground(obs.bodies[:,:,:2],camera[:,None]).astype(np.float32)
        label=appearance.project(feet,live)
    measured=np.full(len(t),RADAR,np.uint8)
    for start in range(0,len(t),2048):
        s=slice(start,start+2048)
        tick=t[s]
        u=xy[s]
        d=_distance(u,track.xy[tick,:22])
        free=~((d<=2.1)&existing[tick]).any(1)
        same=(side[s,None]==np.arange(22)[None]//11)
        paired=(track.source[tick,:22]==CAMERA)&same&clear[tick]&(d<=1.5)
        match[s]=(paired.sum(1)==1)&(((d<=1.6)&existing[tick]).sum(1)==1)&(camera[tick,3]<1.3)
        idx=paired.argmax(1)
        chosen=track.xy[tick,idx]
        current=np.linalg.norm(chosen-u,axis=1)
        moving=match[s]&(current<1.10)
        for dt in (-3,3):
            adjacent=np.clip(tick+dt,0,len(live)-1)
            other=track.xy[adjacent,idx]
            moving&=((group[adjacent]==group[tick])&direct[adjacent,idx]
                     &(np.linalg.norm(other-u,axis=1)>current+.55)
                     &(np.linalg.norm(other-chosen,axis=1)<5.4))
        motion[s]=moving
        # A stale bank can agree with a stationary player by chance.
        # Compare moving feet at the actual timestamp against both adjacent
        # exposures, with the same matching rule in both directions.
        for direction,dt in enumerate((-1,1)):
            at=tick+dt
            d1=_distance(u,track.xy[at,:22])
            speed=np.linalg.norm(track.xy[tick,:22]-track.xy[at,:22],axis=2)
            observed=((track.source[tick,:22]==CAMERA)&(track.source[at,:22]==CAMERA)
                      &clear[tick]&clear[at]&same&(speed>.45)&(speed<2.2)&(camera[tick,3:4]<1.25)
                      &(camera[at,3:4]<1.25))
            best=np.where(observed,np.minimum(d,d1),999.)
            j=best.argmin(1)
            i=np.arange(len(j))
            valid=(best[i,j]<1.55)&((best<2.1).sum(1)==1)
            votes[s,direction]=np.where(valid,np.clip(d1[i,j]-d[i,j],-.8,.8),0.)
        own=_distance(u,points[tick])
        unique=((own<=2.1)&(glyphs[tick,:,3]!=0)).sum(1)==1
        primary=obs.radar[tick]
        dist=_distance(u,(primary[:,:,:2]-ORIGIN)*SCALE)
        fixed=(primary[:,:,2:4].max(2)>=128)|(primary[:,:,4]>=85)
        keep=free&unique&~((dist<=2.1)&fixed).any(1)

        pose=camera[tick]
        reliable=pose[:,3]<1.45
        with np.errstate(divide='ignore',invalid='ignore'):
            screen=project(u,np.zeros(len(u)),pose)
        central=(screen[:,0]>56)&(screen[:,0]<904)&(screen[:,1]>62)&(screen[:,1]<467)
        viewed[s]=central&(pose[:,3]<1.3)
        body=obs.bodies[tick]
        bxy=ground(body[:,:,:2],pose[:,None]).astype(np.float32)
        dd=_distance(u,bxy)
        near=(dd<=2.1)&(body[:,:,3]>.3)
        visible=near.any(1)
        # Match a strong, independently measured shirt only. A body without
        # a known team, a crowded match or a missing centre-camera foot vetoes
        # the HUD claim. A camera measurement always has pitch priority.
        if label is not None:
            i,j=np.nonzero(near&(near.sum(1)==1)[:,None]&reliable[:,None]&keep[:,None])
            if len(i):
                where=tick[i]
                pos=bxy[i,j]
                occupied=(_distance(pos,track.xy[where,:22])<=2.1)&existing[where]
                competing=(_distance(pos,points[where])<=2.1)&(glyphs[where,:,3]!=0)
                hit=((label[where,j]==side[s][i])&(body[i,j,3]>.50)&(dd[i,j]<1.5)
                     &(competing.sum(1)==1)&~occupied.any(1))
                u[i[hit]]=pos[hit]
                measured[start+i[hit]]=CAMERA
        keep&=~reliable|(~central&~visible)|(measured[s]==CAMERA)
        selected[s]=keep
    agree=np.bincount(t[match],minlength=len(live))
    seen=np.bincount(t[viewed],minlength=len(live))
    ticks=np.arange(len(live))
    lo=np.maximum(ticks-8,np.maximum.accumulate(np.where(cut,ticks,0)))
    hi=np.minimum(ticks+9,np.minimum.accumulate(np.where(np.r_[cut[1:],True],ticks+1,len(ticks))[::-1])[::-1])
    def window(v):
        count=np.r_[0,np.cumsum(v)]
        return count[hi]-count[lo]
    total=window(agree)
    dynamic=np.bincount(t[motion],minlength=len(live))
    synced=(total>=5)&(window(agree>0)>=3)&(total>=.65*window(seen))
    synced&=(window(dynamic>=1)>=2)
    lo=np.maximum(ticks-24,np.maximum.accumulate(np.where(cut,ticks,0)))
    hi=np.minimum(ticks+25,np.minimum.accumulate(np.where(np.r_[cut[1:],True],ticks+1,len(ticks))[::-1])[::-1])
    for values in votes.T:
        score=window(np.bincount(t,weights=values,minlength=len(live)))
        compare=window(np.bincount(t[values!=0],minlength=len(live)))
        synced&=(compare>=10)&(score>.16*compare)
    selected&=synced[t]
    # The official detector can reject a physical foot that the primary
    # association never selected. Its exclusion applies to every slot.
    if appearance is not None and appearance.objections is not None:
        times,positions,_=appearance.objections
        if len(times):
            possible=np.where(selected&np.isin(t,times))[0]
            for i in possible:
                if np.any(np.linalg.norm(positions[times==t[i]]-xy[i],axis=1)<=2.1):
                    selected[i]=False
    return t[selected],xy[selected],side[selected],measured[selected]


def _endpoints(track,cut):
    direct=track.direct[:,:22]
    support=track.supported[:,:22]
    n=len(cut)
    ticks=np.arange(n,dtype=np.int32)[:,None]
    prev=np.maximum.accumulate(np.where(direct,ticks,-1),axis=0)
    nex=np.minimum.accumulate(np.where(direct,ticks,n)[::-1],axis=0)[::-1]
    count=np.vstack([np.zeros((1,22),np.int32),np.cumsum(support&~direct,axis=0,dtype=np.int32)])
    return np.cumsum(cut),direct,support,prev,nex,count,_uncontested(track)


def _candidates(track,own,prevpos,t,xy,side,context):
    """Require a reachable, unbranched current path and measured neighbours."""
    group,direct,support,prev,nex,count,clean=context
    n=len(group)
    raw=track.xy[:,:22]
    allowed=(side[:,None]==np.arange(22)[None]//11)&~support[t]
    cols=np.arange(22)[None]

    def direction(table,step):
        times=table[t]
        at=np.clip(times,0,n-1)
        back=np.clip(at+step,0,n-1)
        gap=abs(times-t[:,None])
        near=(gap>=1)&(gap<=12)&(group[at]==group[t,None])&allowed&(times>=0)&(times<n)
        origin=raw[at,cols]
        d=_distance(xy,origin)
        valid=near&(d<np.minimum(2.15*gap,1.6*gap+.85))
        other=raw[back,cols]
        stable=(direct[back,cols]&(back!=at)&(group[at]==group[back])&(np.linalg.norm(other-origin,axis=2)<=2.15))
        vel=np.where(stable[:,:,None],origin-other,0.)
        prediction=origin+vel*np.minimum(3.2,gap)[:,:,None]
        err=_distance(xy,prediction)
        check=(err<=1.35+.53*gap)
        cost=(.7*err+.3*d)/np.sqrt(np.maximum(gap,1))+.12*gap
        # An established route needs additional measured points near its
        # endpoint. One isolated short hit cannot launch a long extension.
        carried=count[np.maximum(at,t[:,None]),cols]!=count[np.minimum(at,t[:,None]),cols]
        # A disputed crossing remains a competing route, but neither a
        # disputed point nor its transient velocity may seed new evidence.
        solid=valid&stable&check&(cost<3.2)&~carried
        solid&=clean[at,cols]&clean[back,cols]&clean[t]
        return solid,np.where(solid,cost,999.),gap,valid&(err<2.1+.77*gap)
    a,ca,la,ra=direction(prev,-1)
    b,cb,lb,rb=direction(nex,1)
    score=np.minimum(ca,cb)-.5*(a&b)
    j=score.argmin(1)
    i=np.arange(len(t))
    low=score[i,j]
    score[i,j]=999.
    spare=ra|rb
    spare[i,j]=False
    clear=(low<3.2)&(score.min(1)>low+.75)&~spare.any(1)
    # A tight same-side visual neighbour in at least one adjacent exposure
    # supplies local continuity even where that peak was not assigned.
    neighbours=np.zeros(len(t),int)
    for step in (-1,1):
        times=t+step
        rows=own[times]
        same=np.where(side[:,None]==0,rows[:,:,2],rows[:,:,3])
        opposite=np.where(side[:,None]==0,rows[:,:,3],rows[:,:,2])
        points=(rows[:,:,:2].astype(float)-ORIGIN)*SCALE
        hits=(_distance(xy,points)<2.05)&(same>=164)&(opposite<72)&(rows[:,:,4]<85)
        marker=prevpos[times]
        points=(marker[:,:,:2].astype(float)-ORIGIN)*SCALE
        additional=(_distance(xy,points)<2.05)&(marker[:,:,2]==side[:,None])&(marker[:,:,3]>=138)
        nearby=_distance(xy,raw[times])<2.10
        same_measured=nearby[i,j]&direct[times,j]&clean[times,j]
        credible=(hits.sum(1)+additional.sum(1)==1)|same_measured
        neighbours+=credible
        # A nearby estimate cannot support a measurement, but it does
        # reserve a body during an uncertain crossing or close tackle.
        occupied=nearby&support[times]
        occupied[i,j]=False
        clear&=~occupied.any(1)
    # Only the two-sided case may reach out to two seconds. A single
    # established endpoint needs a shorter, independently supported link.
    distance=np.minimum(np.where(a[i,j],la[i,j],99),np.where(b[i,j],lb[i,j],99))
    mutual=a[i,j]&b[i,j]
    unilateral=(low<2.45)&(distance<=6)&(neighbours>=1)
    close=mutual&(neighbours>=1)
    robust=clear&(unilateral|close)&((neighbours==2)|(distance<=2)|mutual)
    # A distant second absence is still an alternative owner. With more
    # than one missing teammate, rely only on a directly adjacent anchor
    # or a common measured path from both sides of the gap.
    robust&=(allowed.sum(1)==1)|(distance==1)|mutual
    for step in (-1,1):
        target=t+step
        near=support[target,j]
        edge=np.linalg.norm(xy-raw[target,j],axis=1)
        robust&=~near|(edge<=2.25)
    return i[robust],j[robust]


def recover(track,obs,appearance):
    """Commit unique physical readings simultaneously. Preserve prior evidence."""
    if getattr(obs,"glyphs",None) is None:
        return 0
    cut=_boundaries(track)
    glyphs=trusted_radar(track,obs.glyphs)
    t,xy,side,kind=_measured(track,obs,appearance,cut,glyphs)
    if not len(t):
        return 0
    own=trusted_radar(track,obs.radar)
    context=_endpoints(track,cut)
    choices=[]
    slots=[]
    for start in range(0,len(t),2048):
        s=slice(start,start+2048)
        i,j=_candidates(track,own,glyphs,t[s],xy[s],side[s],context)
        if len(i):
            choices.append(i+start)
            slots.append(j)
    if not choices:
        return 0
    i,j=np.concatenate(choices),np.concatenate(slots)
    u=t[i]
    claims=np.zeros((len(track.pts),22),np.uint8)
    np.add.at(claims,(u,j),1)
    chosen=(claims[u,j]==1)&(track.source[u,j]==ABSENT)
    if appearance is not None and appearance.withheld is not None:
        chosen&=~appearance.withheld[u,j]
    tentative=np.full_like(track.xy[:,:22],np.nan)
    tentative[u,j]=xy[i]
    for start in range(0,len(i),2048):
        s=slice(start,start+2048)
        near=_distance(xy[i[s]],tentative[u[s]])<=2.1
        chosen[s]&=near.sum(1)==1
    for step in (-1,1):
        candidate=tentative[u+step,j]
        edge=np.linalg.norm(xy[i]-candidate,axis=1)
        chosen&=~np.isfinite(edge)|(edge<=2.25)
    i,j=i[chosen],j[chosen]
    u=t[i]
    track.xy[u,j]=xy[i]
    track.source[u,j]=kind[i]
    track.sigma[u,j]=10
    measured=kind[i]==CAMERA
    ct,cj=u[measured],j[measured]
    track.sigma[ct,cj]=np.maximum(10,np.ceil(track.camera[ct,3]*10)).astype(np.uint8)
    np.bitwise_or.at(track.disputes,u,(1<<j).astype(np.uint32))
    return len(i)
