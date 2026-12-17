"""Track independently, align the results and choose measurements before filling gaps."""
from collections import Counter
from dataclasses import replace
import numpy as np
from .pitch_first import solve,resolve,distance,match,ball_path,CAMERA,RADAR,PEER,ESTIMATE


def agreement(primary,secondary,one,two):
    # Reject time-shifted or reversed registrations, including local clock drift.
    good=set()
    stats=Counter()
    for t,ok in enumerate(primary.live):
        if not ok or not secondary.live[t]:continue
        aligned=wrong=offset=0
        for s in (0,1):
            row=[p[1:3] for p in one[s][t] if p[3]!=ESTIMATE]
            def hits(k,u):
                return len(match(row,[p[1:3] for p in two[k][u] if p[3]!=ESTIMATE],1.8))
            aligned+=hits(s,t)
            wrong+=hits(1-s,t)
            if t>=9:offset+=hits(s,t-9)
        stats.update(aligned=aligned,reverse=wrong,delayed=offset)
        if aligned>=5 and aligned>=wrong*2:good.add(t)
    if len(good)<12 or stats["aligned"]<2*max(stats["reverse"],stats["delayed"]):
        return set(),stats
    ordered=sorted(good)
    for a,b in zip(ordered,ordered[1:]):
        if 1<b-a<=30 and all(primary.live[t] and secondary.live[t] and t not in primary.cuts
                              and t not in secondary.cuts for t in range(a+1,b+1)):
            good.update(range(a+1,b))
    # A primary dropout may reach a shot edge. Use up to one second of
    # peer evidence after a stable lock. Never cross a cut in either feed.
    locked=set(good)
    for t in ordered:
        for step in (1,-1):
            if t+step in locked or any(t-step*j not in locked for j in (1,2)):continue
            for j in range(1,7):
                u=t+step*j
                if (not 0<=u<len(primary.live) or not primary.live[u] or not secondary.live[u]
                        or max(u,u-step) in primary.cuts or max(u,u-step) in secondary.cuts):break
                if sum(len(one[s][u]) for s in (0,1))>=8:break
                good.add(u)
    return good,stats


def quality(scene,output,t,s,p):
    groups,_,fits,_,_=output
    xy=p[1:3]
    # Relative evidence scores, not calibrated probabilities.
    score=2. if p[3]==RADAR else 1.8
    if p[3]==CAMERA:
        fit=fits[t]
        score+=.6 if fit[2]>0 and fit[3]<.85 else .15
        if any(distance(xy,r)<1.6 for r in scene.radar[t][s]):score+=1.
    for i in (t-1,t+1):
        if not 0<=i<len(scene.live) or max(t,i) in scene.cuts:continue
        if any(q[3]!=ESTIMATE and q[0]==p[0] and q[4]==p[4] and distance(q[1:3],xy)<1.9
               for q in groups[s][i]):
            score+=.55
    return score


def sustained(scene,output,trusted,t,s,p,cuts):
    """Track a peer body across a five-sample window, respecting shot boundaries."""
    support=0
    for step in (-1,1):
        last=p
        for dt in (1,2):
            u=t+step*dt
            if u not in trusted or max(u,u-step) in scene.cuts or max(u,u-step) in cuts:
                break
            q=next((x for x in output[0][s][u] if x[3]!=ESTIMATE
                    and x[0]==p[0] and x[4]==p[4]),None)
            if not q or distance(last[1:3],q[1:3])>2.45:
                break
            support+=1
            last=q
    return support


def align_coordinates(one,two,trusted,primary,secondary):
    """Estimate small residual HUD translation from distinct paired bodies.

    Neither the ball nor any estimate participates in this calibration.
    """
    shifts={}
    for t in trusted:
        offsets=[]
        for s in (0,1):
            a=[p[1:3] for p in one[0][s][t] if p[3]!=ESTIMATE]
            b=[p[1:3] for p in two[0][s][t] if p[3]!=ESTIMATE]
            offsets.extend(np.subtract(a[i],b[j]) for i,j in match(a,b,2.2))
        if len(offsets)>=6:
            shifts[t]=np.median(offsets,axis=0)
    for t in trusted:
        nearby=[v for u in range(t-4,t+5) if (v:=shifts.get(u)) is not None
                and all(j in trusted and j not in primary.cuts and j not in secondary.cuts
                        for j in range(min(t,u)+1,max(t,u)+1))]
        if len(nearby)<3:continue
        dx,dy=np.median(nearby,axis=0)
        if distance((dx,dy),(0,0))>1.3:continue
        for side in two[0]:
            for p in side[t]:
                p[1:3]=[round(float(p[1]+dx),3),round(float(p[2]+dy),3)]
        if two[1][t]:
            p=two[1][t]
            p[:2]=[round(float(p[0]+dx),3),round(float(p[1]+dy),3)]


def follow_peer(primary,secondary,one,two,trusted):
    """Follow a registered secondary shot into a fully blind primary interval.

    Require an adjacent multi-frame lock, continuous same-side movement in
    the second feed, and a dense constellation. No primary identity crosses.
    """
    extra=set()
    def row(s,t):
        return [p[1:3] for p in two[0][s][t] if p[3]!=ESTIMATE]
    for t in trusted:
        for step in (1,-1):
            if t+step in trusted or any(t-j*step not in trusted for j in (1,2,3)):continue
            for j in range(1,61):
                u=t+j*step
                if not 0<=u<len(primary.live) or u in trusted:break
                if j>36 and not any(p[0]=='corner' for p in (primary.pitch_cues or {}).get(u,())):break
                if not primary.live[u] or not secondary.live[u] or max(u,u-step) in secondary.cuts:break
                if any(p[3]!=ESTIMATE for side in one[0] for p in side[u]):break
                counts=[len(match(row(s,u),row(s,u-step),2.2)) for s in (0,1)]
                if min(counts)<3 or sum(counts)<9:break
                if sum(len(row(s,u)) for s in (0,1))<12:break
                if u not in two[2] and sum(map(len,secondary.radar[u]))<12:break
                extra.add(u)
    return extra


def combine(primary,secondary,decisions=None):
    # Remove the old supplemental radar before running either independent tracker.
    first=replace(primary,peer={})
    one=solve(first)
    primary.additional_poses=first.additional_poses
    two=solve(secondary)
    trusted,stats=agreement(first,secondary,one[0],two[0])
    # A primary cut need not interrupt the other camera's time lock. Use
    # its own independently registered pitch while the primary has no fit.
    # No motion path or label is propagated through the primary cut.
    fallback=set()
    for t in trusted:
        for step in (1,-1):
            if t+step in trusted or any(t-j*step not in trusted for j in (1,2,3)):continue
            for j in range(1,49):
                u=t+j*step
                if (not 0<=u<len(first.live) or not first.live[u] or not secondary.live[u]
                        or max(u,u-step) in secondary.cuts or u in trusted):break
                if u in one[2] and sum(len(g[u]) for g in one[0])>=8:break
                fit=two[2].get(u)
                if fit and fit[2]>=7 and fit[3]<1 and sum(len(g[u]) for g in two[0])>=12:
                    fallback.add(u)
    stats["independent_registration"]=len(fallback)
    trusted.update(fallback)
    stats["trusted_ticks"]=len(trusted)
    stats["secondary_camera_balls"]=sum(bool(p and p[2]==CAMERA) for p in two[1])
    stats["secondary_camera_players"]=sum(p[3]==CAMERA for side in two[0] for row in side for p in row)
    if not trusted:
        return solve(primary),dict(stats)
    align_coordinates(one,two,trusted,first,secondary)
    independent=follow_peer(first,secondary,one,two,trusted)
    player_lock=trusted|independent
    stats['secondary_only']=len(independent)
    groups=[]
    for s in (0,1):
        fixed=first.symbols if s==0 else ()
        observations=[]
        streak={}
        active=set()
        for t,rows in enumerate(one[0][s]):
            if t not in trusted or t in first.cuts or t in secondary.cuts:
                streak.clear()
                active.clear()
            next_streak={}
            next_active=set()
            a=[p for p in rows if p[3]!=ESTIMATE]
            b=[p for p in two[0][s][t] if p[3]!=ESTIMATE] if t in player_lock else []
            pairs=dict(match([p[1:3] for p in a],[q[1:3] for q in b],2.2))
            used=set(pairs.values())
            chosen=[]
            sources={}
            for j,p in enumerate(a):
                label=None if fixed and p[0]<0 else p[0]
                if j in pairs:
                    q=b[pairs[j]]
                    track=(p[0],p[4],q[0],q[4])
                    gain=quality(secondary,two,t,s,q)-quality(first,one,t,s,p)
                    if gain>.25:
                        next_streak[track]=streak.get(track,0)+1
                    if (next_streak.get(track,0)>=3 or track in active and gain>=-.45):
                        next_active.add(track)
                        chosen.append([*q[1:3],label,PEER,q[0]])
                        sources[q[0]]=[q[3],round(quality(first,one,t,s,p),2),
                                       round(quality(secondary,two,t,s,q),2)]
                        stats["replace_camera" if q[3]==CAMERA else "replace_radar"]+=1
                        continue
                chosen.append([*p[1:3],label,p[3],p[5]])
            extras=[(quality(secondary,two,t,s,q),j,q) for j,q in enumerate(b) if j not in used]
            streak,active=next_streak,next_active
            # Short two-sided primary paths are often more precise than a
            # competing camera in a crowd. Require spatial corroboration.
            protected=[p[1:3] for p in rows if p[3]==ESTIMATE and p[6]-p[5]<=7]
            occupied=len(a)+len(protected)
            # A brief full occlusion bounded by dense primary observations
            # should not force nearby, unmatched peers into arbitrary slots.
            if not a and protected:
                extras=[item for item in extras if any(distance(item[2][1:3],x)<=.85 for x in protected)]
            for score,j,q in sorted(extras,reverse=True):
                if len(chosen)>=11 or score<2.8:break
                if sustained(secondary,two,player_lock,t,s,q,first.cuts)<2:continue
                if any(distance(q[1:3],p)<2.4 for p in chosen):continue
                if protected:
                    gap=min(distance(q[1:3],p) for p in protected)
                    if gap>.85 and (gap<2.5 or occupied>=10):continue
                    if .45<gap<=.85 and score<3.35:continue
                chosen.append([*q[1:3],None if fixed else -100-q[0],PEER,q[0]])
                sources[q[0]]=[q[3],None,round(score,2)]
                stats["add_camera" if q[3]==CAMERA else "add_radar"]+=1
            observations.append(chosen)
            if decisions is not None and sources:
                decisions.setdefault(t,{})[("team","other")[s]]=sources
        groups.append(resolve(observations,first.live,first.cuts,fixed,18))
    candidates={}
    for t in trusted:
        p=two[1][t]
        if not p or p[2]==ESTIMATE:continue
        adjacent=sum(bool(i in trusted and max(t,i) not in first.cuts and max(t,i) not in secondary.cuts
                          and two[1][i] and two[1][i][2]!=ESTIMATE and distance(p,two[1][i])<6)
                     for i in (t-1,t+1))
        if not adjacent:continue
        corroborated=secondary.radar_ball[t] and two[4][t] and distance(two[4][t],secondary.radar_ball[t])<2
        score=3.25 if corroborated else 1.35+.3*adjacent
        if one[1][t]:
            delta=distance(one[1][t],p)
            if one[1][t][2]==ESTIMATE and delta>.8:continue
            if delta>3 and not corroborated:continue
        if not corroborated and any(one[1][j] and one[1][j][2]!=ESTIMATE
                and distance(one[1][j],p)>2+5*abs(j-t)
                for j in range(max(t-4,0),min(t+5,len(first.live))) if j in trusted):
            continue
        candidates[t]=(p,score)
    ball=ball_path(first,one[4],alternate=candidates,fits=one[2])
    stats["peer_ball_ticks"]=sum(bool(p and p[2]==PEER) for p in ball)
    if decisions is not None:
        for t,p in enumerate(ball):
            if p and p[2]==PEER:
                decisions.setdefault(t,{})["ball"]=two[1][t][2]
    return (groups,ball,*one[2:]),dict(stats)
