"""Extend isolated, measured handles with fixture-local controller evidence.

The pointer is never an identity on its own. Its colour must survive disjoint
time checks, and the same player must be explicitly named in the current
unbroken tracklet. A missing pointer produces no controller observation.
"""
from collections import Counter, defaultdict
import numpy as np

from siege_engine.tracking.ball import ground
from siege_engine.tracking.registration import trusted_radar
from siege_engine.tracking.pitch import radar_xy
from .attribution import Cue


def _training(ticks,block):
    """Withhold a whole 30-second interval and ten seconds on either side."""
    earlier=block*180-60
    later=(block+1)*180+60
    other={t for t in ticks if t<earlier or t>=later}
    return len(other)>=4 and len({t//180 for t in other})>=3


def _palette(markers,live,matches,clubs,orientation,keepers):
    """No transfer between matches, shared whites, or reused palette slots."""
    reliable=(live[:,None]&(markers[:,:,3]>=.70)&
              (markers[:,:,2]>=4)&(markers[:,:,2]<=14))
    palette=defaultdict(lambda:defaultdict(set))
    for cue,k,hit in matches:
        t=cue.tick
        if not reliable[t,k]:
            continue
        x,y,c=markers[t,k,:3]
        if abs(x-hit["x"])>3 or not 6<=y-hit["y"]<=15:
            continue
        eligible=(cue.direct and cue.kind=="handle" and cue.uid not in keepers
                  and (clubs[cue.uid]^orientation)==cue.slot//11)
        # A conflicting shirt or side blocks the colour even if that hit
        # could not have served as a training example itself.
        pair=palette[int(c)][cue.uid]
        if eligible:
            pair.add(t)
        elif cue.direct:
            palette[int(c)][None].add(t)
    labels={}
    for colour,people in palette.items():
        if len(people)!=1 or None in people:
            continue
        uid,ticks=next(iter(people.items()))
        if len(ticks)<5:
            continue
        visible=reliable&(markers[:,:,2]==colour)
        time,k=np.nonzero(visible)
        # Nearby players can detect the very same pointer. Count distinct
        # coordinates once for the global check, reject duplicates locally.
        pixel=(time*540+markers[time,k,1].astype(int))*960+markers[time,k,0].astype(int)
        count=np.bincount(np.unique(pixel)//(960*540),minlength=len(live))
        total=np.count_nonzero(count)
        if total<100 or np.count_nonzero(count>1)*200>=total:
            continue
        training={t for t in ticks if count[t]==1}
        tested={t//180 for t in training if _training(training,t//180)}
        if len(tested)<3:
            continue
        labels[colour]=(uid,training,tested,visible.sum(1)==1)
    users=Counter(label[0] for label in labels.values())
    return {c:data for c,data in labels.items() if users[data[0]]==1}


def _measured_markers(track,obs,groups,colour,unique,side):
    """Check the raw camera body against an independently isolated radar point."""
    m=obs.markers
    t,k=np.nonzero(unique[:,None]&(m[:,:,2]==colour)&(m[:,:,3]>=.73))
    if not len(t):
        return []
    b=obs.bodies[t,k]
    pointer=m[t,k]
    pose=track.pose(t)
    ok=((b[:,3]>=.64)&(abs(b[:,0]-pointer[:,0])<=8)
        &(np.ptp(pointer[:,4:7],axis=1)>=48)&(pose[:,3]<=1.3)
        &np.isfinite(pose).all(1)&~track.blocked[t])
    heads=obs.bodies[t]
    dx=abs(heads[:,:,0]-pointer[:,None,0])
    dy=heads[:,:,1]-heads[:,:,2]-pointer[:,None,1]
    head=dy[np.arange(len(t)),k]
    ok&=(head>=1)&(head<=21)
    ok&=(((heads[:,:,3]>=.56)&(dx<14)&(dy>=0)&(dy<=23)).sum(1)==1)
    t,k,b,pose=t[ok],k[ok],b[ok],pose[ok]
    if not len(t):
        return []
    camera=ground(b[:,:2],pose)
    d=np.linalg.norm(track.xy[t,:22]-camera[:,None],axis=-1)
    d[~track.supported[t,:22]]=np.inf
    slot=np.argmin(d,axis=1)
    nearest,other=np.partition(d,1,axis=1)[:,:2].T
    ok=((slot//11==side)&(nearest<=1.5)&(nearest+1.1<=other)
        &track.direct[t,slot]&(groups[t,slot]>=0))
    # A track may already have used the marker for its kit class. Require
    # corroborating team geometry without using that classification again.
    radar=trusted_radar(track,obs.radar)[t]
    world=radar_xy(track,radar,ticks=t)
    dist=np.linalg.norm(world-camera[:,None],axis=-1)
    confidence=radar[:,:,2:4].astype(np.int16)
    same=confidence[:,:,side]
    other=confidence[:,:,1-side]
    ok&=((dist<=1.5)&(same>=175)&(same>other+48)).any(1)
    ok&=(((dist<=2.1)&(confidence.max(2)>=155)).sum(1)==1)
    return [(int(a),int(s)) for a,s in zip(t[ok],slot[ok],strict=True)]


def extend(track,obs,groups,matches,clubs,orientation,keepers):
    """Produce secondary, directly witnessed controller ticks only."""
    if obs.markers is None or orientation not in (0,1):
        return [],{}
    labels=_palette(obs.markers,track.live,matches,clubs,orientation,keepers)
    result=[]
    checks=[]
    for colour,(uid,training,tested,unique) in labels.items():
        anchors=defaultdict(set)
        ambiguous=set()
        for cue,k,hit in matches:
            fragment=groups[cue.tick,cue.slot]
            if cue.uid!=uid:
                ambiguous.add(fragment)
            elif (cue.tick in training and cue.direct
                  and obs.markers[cue.tick,k,2]==colour):
                anchors[fragment].add(cue.tick)
        side=clubs[uid]^orientation
        rows=_measured_markers(track,obs,groups,colour,unique,side)
        # Measure agreement again on held-out text windows after projection.
        # The same-frame name is never emitted as a second marker witness.
        verified={t//180 for t,j in rows if t//180 in tested
                  and t in anchors.get(groups[t,j],())}
        if len(verified)<3:
            continue
        before=len(result)
        hits=defaultdict(list)
        allowed={}
        for t,j in rows:
            fragment=groups[t,j]
            if fragment in ambiguous or fragment not in anchors:
                continue
            nearest=min(abs(t-a) for a in anchors[fragment])
            if nearest>48:
                continue
            block=t//180
            if block not in allowed:
                allowed[block]=_training(training,block)
            if allowed[block]:
                hits[fragment].append((t,j))
        for fragment,rows in hits.items():
            chunks=np.split(np.arange(len(rows)),np.flatnonzero(
                np.diff([t for t,_ in rows])>2)+1)
            for chunk in chunks:
                if len(chunk)<4:
                    continue
                first,last=rows[chunk[0]][0],rows[chunk[-1]][0]
                if (len(chunk)<.7*(last-first+1) or
                        not any(first<=t<=last for t in anchors[fragment])):
                    continue
                for i in chunk:
                    t,j=rows[i]
                    if t not in training:
                        result.append(Cue(j,uid,t,"verified_marker",.77,False))
        checks.append(dict(colour=colour,training=len(training),windows=len(verified),
                           bound=len(result)-before))
    return result,dict(accepted=len(result),checks=checks)
