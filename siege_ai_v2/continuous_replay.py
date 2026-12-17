"""Display-only reconstruction. Never feed forecast or reference points to the tracker."""
from bisect import bisect_left
from collections import Counter
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .pitch_first import METRES,match
from .replay_motion import between, distance
from .trajectory_learning import fit,forecast

BRIDGE, FORECAST, REFERENCE = 5, 6, 7


def nearest(times,t):
    j=bisect_left(times,t)
    return min(times[max(j-1,0):j+1], key=lambda x:abs(x-t))


def shots(frames,ball=False):
    first=None
    for t,f in enumerate(frames):
        if first is not None and (not f["live"] or f["cut"] or
                                  ball and (f.get("stop") or frames[t-1].get("stop"))):
            yield first,t
            first=None
        if first is None and f["live"]:
            first=t
    if first is not None:
        yield first,len(frames)


def predict(track,t,ball=False,neighbors=(),models=None):
    """Use only the original path. Never extrapolate from a previous forecast."""
    times,points=track
    j=bisect_left(times,t)
    if 0<j<len(times):
        a,b=times[j-1:j+1]
        p,q=points[a],points[b]
        if b-a<=(19 if ball else 37) and distance(p,q)<=(7.4 if ball else 2.45)*(b-a):
            return between(p,q,(t-a)/(b-a)),BRIDGE,[a,b]
    a=nearest(times,t)
    p=points[a]
    if models:
        learned=forecast(points,t,a,models,ball)
        if learned:
            xy,history=learned
            return xy,FORECAST,history
    if abs(t-a)>(3 if ball else 6):
        # A player outside the camera can still move with the local unit.
        # Only use contemporaneous teammates observed at both endpoints.
        if not ball and abs(t-a)<=18:
            shifts=[np.subtract(path[t],path[a]) for _,path in neighbors
                    if a in path and t in path and distance(p,path[a])<30
                    and distance(path[a],path[t])<1.6*abs(t-a)]
            if len(shifts)>=4:
                delta=np.median(shifts,axis=0)
                xy=np.add(p,delta)
                if (np.median(np.linalg.norm((shifts-delta)*METRES,axis=1))<2.5
                        and 12<=xy[0]<=211 and 8<=xy[1]<=119):
                    return xy.round(3).tolist(),FORECAST,[a]
        return p,REFERENCE,[a]
    u=a+(1 if t<a else -1)
    if u in points and distance(p,points[u])<=(4 if ball else 1.8):
        # Damped velocity, bounded at two samples' displacement.
        x,y=between(p,points[u],-2*(1-.5**abs(t-a)))
        return [min(211,max(12,x)),min(119,max(8,y))],FORECAST,[a,u]
    return p,FORECAST,[a]


def assign(rows,lo,hi,seed):
    """Follow all eleven from the densest sample in both directions.

    The seed can come from another shot only as an anonymous spatial reference.
    It cannot supply an observation, velocity, identity or interpolation endpoint.
    """
    pivot=max(range(lo,hi),key=lambda t:len(rows[t]))
    paths=[{} for _ in range(11)]
    for step,end in ((1,hi),(-1,lo-1)):
        last=rows[seed].copy()
        clock=[None]*11
        velocity=np.zeros((11,2))
        for t in range(pivot,end,step):
            targets=rows[t]
            if not targets:
                continue
            if t==pivot and t==seed:
                pairs=enumerate(range(11))
            else:
                pos=np.array([p[1:3] for p in last])
                age=np.array([abs(t-a) if a is not None else 20 for a in clock])
                ahead=pos+velocity*np.minimum(age,2)[:,None]
                coords=np.array([p[1:3] for p in targets])*METRES
                cost=cdist(ahead*METRES,coords)+np.minimum(age,10)[:,None]*.12
                # Minimise impossible assignments first. A single returning
                # body should not displace a chain of nearby active tracks.
                feasible=cdist(pos*METRES,coords)<=.65+1.85*age[:,None]
                cost+=100*((~feasible)&(age[:,None]<20))
                for i,p in enumerate(last):
                    if clock[i] is None:
                        continue
                    for j,q in enumerate(targets):
                        if p[0]==q[0] and p[4]==q[4]:
                            cost[i,j]-=3
                pairs=zip(*linear_sum_assignment(cost))
            for i,j in pairs:
                p=targets[j]
                if clock[i] is not None and distance(last[i][1:3],p[1:3])>1.95*abs(t-clock[i])+.95:
                    continue
                velocity[i]=0
                if clock[i] is not None and abs(t-clock[i])==1 and distance(last[i][1:3],p[1:3])<2:
                    velocity[i]=np.subtract(p[1:3],last[i][1:3])
                clock[i]=t
                last[i]=p
                paths[i][t]=p
    return paths


def consistent(path):
    """Maximum support path in time order. Outliers never become bridge anchors."""
    nodes=[]
    best=(0.,None)
    for t,p in sorted(path.items()):
        value,parent=0.,None
        for node in reversed(nodes):
            total,u,q,_=node
            if total<=value:
                # Scores need not be monotone, but prefix maxima are.
                if node.prefix<=value:break
                continue
            dt=t-u
            d=distance(p[1:3],q[1:3])
            if d>1.95*dt+.95:continue
            penalty=.09*d+.35*(dt>1)
            if dt==1 and node[3] and node[3][1]==u-1:
                r=node[3][2]
                penalty+=.18*distance(p[1:3],(2*q[1]-r[1],2*q[2]-r[2]))
            if total-penalty>value:
                value,parent=total-penalty,node
        weight=.35 if p[3]==2 else 1.5
        node=Node((value+weight,t,p,parent))
        if node[0]>best[0]:best=node[0],node
        node.prefix=best[0]
        nodes.append(node)
    kept={}
    node=best[1]
    while node:
        _,t,p,node=node
        kept[t]=p
    return kept


class Node(tuple):
    """Trajectory hypothesis with an upper bound for earlier observations."""


def reconnect(assigned,frag,lo,stats):
    """Match all tails at a reappearance. Preserve every existing observation."""
    start,end=min(frag),max(frag)
    for k,path in enumerate(assigned):
        if not path or min(path)-lo<len(frag)*.65:continue
        for split in range(min(path),max(start,min(path)-8),-1):
            heads=[{u:p for u,p in q.items() if u<split} for q in assigned]
            tails=[{u:p for u,p in q.items() if u>=split} for q in assigned]
            if not all(tails) or any(not h for i,h in enumerate(heads) if i!=k):continue
            heads[k]={u:[-200-k,*xy,1,lo,j] for u,(xy,j) in frag.items()}
            cost=np.full((len(heads),len(tails)),1e6)
            for i,h in enumerate(heads):
                a=max(h)
                for j,q in enumerate(tails):
                    b=min(q)
                    if b<=a or (i==k and b-a>3):continue
                    d=distance(h[a][1:3],q[b][1:3])
                    if d<=1.95*(b-a)+.9:
                        cost[i,j]=d+6*(i!=j)
            rows,cols=linear_sum_assignment(cost)
            if cost[rows,cols].max()>=1e6:continue
            assigned[:]=[{**heads[i],**tails[j]} for i,j in zip(rows,cols)]
            stats["fragment_readings"]+=len(frag)
            stats["tail_repairs"]+=1
            return True
    return False


def recover_fragments(assigned,radar,lo,hi,stats):
    """Revisit a persistent unclaimed HUD track when a short false path took its slot."""
    if radar is None or all(len(p)>=hi-lo-6 for p in assigned):return
    fragments=[]
    active={}
    for t in range(lo,hi):
        dots=radar[t]
        seen=[p[t][1:3] for p in assigned if t in p]
        for j,dot in enumerate(dots):
            if any(distance(dot,q)<2.2 for q in seen):continue
            tag=dot[2]
            if tag is None:continue
            path=active.get(tag)
            if path:
                u=next(reversed(path))
                if t-u>3 or distance(path[u][0],dot)>2.35*(t-u):path=None
            if not path:
                path=active[tag]={}
                fragments.append(path)
            path[t]=(dot[:2],j)
    for frag in sorted(fragments,key=len,reverse=True):
        if len(frag)<5:break
        start,end=min(frag),max(frag)
        if len(frag)<.65*(end-start+1):continue
        if any(t in path and distance(path[t][1:3],xy)<2.2
               for t,(xy,j) in frag.items() for path in assigned):continue
        if len(frag)>=12 and reconnect(assigned,frag,lo,stats):continue
        proposals=[]
        for k,path in enumerate(assigned):
            # Keep all compatible flanks and require more measured support.
            if sum(t in path for t in frag)>len(frag)//3:continue
            kept={t:p for t,p in path.items() if not start<=t<=end and
                  distance(p[1:3],frag[start if t<start else end][0])<=
                  1.95*min(abs(start-t),abs(end-t))+.9}
            lost=len(path)-len(kept)
            if len(frag)<=2*lost+2:continue
            if any(t not in kept and p[0]>=0 and p[3]==1 for t,p in path.items()):continue
            proposals.append((lost,k,kept))
        if not proposals:continue
        lost,k,kept=min(proposals)
        kept.update({t:[-200-k,*xy,1,lo,j] for t,(xy,j) in frag.items()})
        assigned[k]=kept
        stats["fragment_readings"]+=len(frag)
        stats["fragment_displaced"]+=lost


def recover(assigned,rows,lo,hi,radar,stats):
    """Reconsider unused readings in holes bounded by stable tracks on either side."""
    for step in (1,-1):
        order=range(lo,hi) if step==1 else range(hi-1,lo-1,-1)
        times=[sorted(path) for path in assigned]
        for t in order:
            holes=[i for i,path in enumerate(assigned) if t not in path and path]
            if not holes:continue
            seen=[path[t] for path in assigned if t in path]
            used={p[0] for p in seen}
            candidates=[p for p in rows[t] if p[0] not in used and p[3]!=2]
            if radar is not None:
                used_dots={j for _,j in match([p[1:3] for p in seen if p[3] in (1,3,4)],
                                              radar[t],2.1)}
                for j,p in enumerate(radar[t]):
                    if j in used_dots:continue
                    if any(distance(p,q[1:3])<1.25 for q in seen+candidates):continue
                    candidates.append([-200-j,*p[:2],1,-1,j])
            if not candidates:continue
            cost=np.full((len(holes),len(candidates)),1e5)
            for h,i in enumerate(holes):
                seq=times[i]
                ix=bisect_left(seq,t)
                ends=seq[max(0,ix-1):ix+1]
                if min(abs(t-u) for u in ends)>2:continue
                for j,p in enumerate(candidates):
                    ds=[distance(p[1:3],assigned[i][u][1:3])/abs(t-u) for u in ends]
                    if max(ds)<=2.35:
                        cost[h,j]=sum(ds)/len(ds)
            for h,j in zip(*linear_sum_assignment(cost)):
                if cost[h,j]>=1e5:continue
                i=holes[h]
                p=candidates[j]
                if p[0]<=-200:
                    # The HUD dot recovers position only, never a roster label.
                    p=[-200-i,*p[1:4],lo,p[5]]
                assigned[i][t]=p
                seq=times[i]
                seq.insert(bisect_left(seq,t),t)
                stats["recovered"]+=1


def supported_corridor(frames,a,b,points):
    """Longer ball gaps require sustained observed play along the proposed path."""
    if 20<=b-a<=27 and 25<=distance(points[a],points[b])<=55:
        # A long pass can travel over empty grass. Require the registered
        # pan to follow the ball between two observed player neighbourhoods.
        close=all(any(p[3] in (1,3,4) and distance(p[1:3],points[t])<=3.25
                      for side in ("team","other") for p in frames[t][side]) for t in (a,b))
        fits=[frames[t].get("transform") for t in range(a,b+1)]
        if close and all(fits) and sum(x[2]>0 for x in fits)>=.7*len(fits):
            origins=np.asarray([x[1] for x in fits])
            vector=np.subtract(points[b],points[a])*METRES
            progress=((origins-origins[0])*METRES)@vector/(vector@vector)
            if (.65<=progress[-1]<=1.3 and min(np.diff(progress))>-.08 and
                    max(distance(o,between(points[a],points[b],j/(b-a)))
                        for j,o in enumerate(origins))<=12):
                return True
    if b-a>36 or distance(points[a],points[b])>2.2*(b-a):
        return False
    hits=0
    for t in range(a+1,b):
        xy=between(points[a],points[b],(t-a)/(b-a))
        hits+=any(p[3] in (1,3,4) and distance(p[1:3],xy)<4
                  for side in ("team","other") for p in frames[t][side])
    return hits>=.7*(b-a-1)


def bound_edges(frames,lo,hi,key,k,times,limit):
    """Keep predictions within one feasible step of the preceding reconstruction."""
    if not times:return
    ball=key=="ball"
    offset=0 if ball else 1
    def point(t):
        return frames[t][key] if ball else frames[t][key][k]
    def limit_path(start,end,step):
        for t in range(start+step,end,step):
            p=point(t)
            q=point(t-step)
            a,b=q[offset:offset+2],p[offset:offset+2]
            d=distance(a,b)
            if d>limit:
                p[offset:offset+2]=between(a,b,limit/d)
    limit_path(times[0],lo-1,-1)
    limit_path(times[-1],hi,1)
    for left,right in zip(times,times[1:]):
        if right-left<=(19 if ball else 37):continue
        mid=(left+right)//2
        limit_path(left,mid+1,1)
        limit_path(right,mid,-1)
        # A slot can reappear with a different role after a long loss.
        # Opposing forecasts must not imply a teleport between the halves.
        # Keep the observations, but withdraw the entire conflicting span.
        if (not ball and point(mid)[3]==point(mid+1)[3]==FORECAST
                and distance(point(mid)[1:3],point(mid+1)[1:3])>3):
            for t in range(left+1,right):
                p=point(t)
                if p[3]==FORECAST:
                    frames[t].setdefault('withdrawn_forecasts',{}).setdefault(key,{})[str(k)]=p[1:3]
                p[3]=REFERENCE
                marks=frames[t].get('goal_line',{}).get(key,[])
                if k in marks:marks.remove(k)
        # A long blackout has two one-sided forecasts. Connect the unknown
        # region visually, without converting any of it to supported evidence.
        unknown=[t for t in range(left+1,right) if point(t)[offset+2]==REFERENCE]
        if unknown:
            a,b=unknown[0]-1,unknown[-1]+1
            for t in range(a+1,b):
                p=point(t)
                p[offset+2]=REFERENCE
                point(t)[offset:offset+2]=between(point(a)[offset:offset+2],
                                                  point(b)[offset:offset+2],(t-a)/(b-a))


def carrier(frames,t,a,points):
    """Short ball continuation only when one observed runner stays with it."""
    if not 3<abs(t-a)<=6:return
    step=1 if t>a else -1
    history=[a-j*step for j in range(4)]
    if any(i not in points or frames[i]["ball"][2]==2 for i in history):return
    choices=[]
    for side in ("team","other"):
        if any(len(frames[i][side])!=11 for i in range(history[-1],t+step,step)):continue
        for k,p in enumerate(frames[a][side]):
            if distance(p[1:3],points[a])>2:continue
            track=[frames[i][side][k] for i in range(history[-1],t+step,step)]
            if any(q[3] not in (1,3,4) for q in track):continue
            if any(distance(q[1:3],points[i])>2 for i,q in zip(reversed(history),track)):continue
            if any(distance(p[1:3],q[1:3])>2 for p,q in zip(track,track[1:])):continue
            choices.append(track[-1][1:3])
    if len(choices)==1:return choices[0],FORECAST,history


def touchline_hold(frames,a,b,points):
    """Find a stationary thrower during a prolonged loss at the touchline.

    Require a cluster of directly observed feet outside the playing area,
    a nearby ball endpoint, and enough travel time from *both* endpoints.
    """
    if not 12<=b-a<=60:return
    hypotheses=[]
    for edge,sign in ((11,-1),(117,1)):
        if min(abs(points[i][1]-edge) for i in (a,b))>10:continue
        for key in ("team","other"):
            for k in range(11):
                samples=[]
                for t in range(a+1,b):
                    if len(frames[t][key])!=11:continue
                    p=frames[t][key][k]
                    if p[3] in (1,3,4) and sign*(p[2]-edge)>=-.65:
                        samples.append((t,p[1]))
                if len(samples)<5:continue
                x=float(np.median([v for _,v in samples]))
                ticks=[t for t,v in samples if abs(v-x)<3.5]
                if len(ticks)<5 or ticks[-1]-ticks[0]<6:continue
                hold=[round(x,3),edge]
                if min(distance(hold,points[i]) for i in (a,b))>8:continue
                ticks=[t for t in ticks if distance(hold,points[a])<=4*(t-a)
                       and distance(hold,points[b])<=4*(b-t)]
                if len(ticks)<5 or ticks[-1]-ticks[0]<6:continue
                hypotheses.append((key,k,ticks,hold))
    if len(hypotheses)==1:return hypotheses[0]
    if hypotheses or b-a>42 or a-1 not in points or b+1 not in points:return
    # A throw can resume well inside the field before the HUD reappears.
    # Require outward then inward travel and a sustained cluster of observed
    # bodies on the same boundary. This does not identify a thrower.
    for edge,sign in ((11,-1),(117,1)):
        if min(sign*(points[a][1]-points[a-1][1]),
               sign*(points[b][1]-points[b+1][1]))<1.3:continue
        if abs(points[a][0]-points[b][0])>13:continue
        x=(points[a][0]+points[b][0])/2
        cluster=[]
        for t in range(a+1,b):
            for key in ('team','other'):
                for k,p in enumerate(frames[t][key]):
                    if p[3] in (1,3,4) and sign*(p[2]-edge)>=-2.5 and abs(p[1]-x)<9:
                        cluster.append((t,key,k,p[1]))
        if len(set(t for t,*_ in cluster))<7 or len({key for _,key,*_ in cluster})<2:continue
        hold=[round(float(np.median([v for *_,v in cluster])),3),edge]
        for key,k in sorted({(s,j) for _,s,j,_ in cluster}):
            ticks=[t for t,s,j,v in cluster if s==key and j==k and abs(v-hold[0])<6
                   and distance(hold,points[a])<=4*(t-a) and distance(hold,points[b])<=4*(b-t)]
            if len(ticks)>=5 and ticks[-1]-ticks[0]>=5:
                hypotheses.append((key,k,ticks,hold))
    if hypotheses:return max(hypotheses,key=lambda q:len(q[2]))


def restart_setup(frames,lo,b,points):
    """Before the first reading, require sustained, visible set-piece geometry."""
    if not 8<=b-lo<=48:return
    ball=points[b]
    center=distance(ball,(111,64))<3
    corner=min(distance(ball,(x,y)) for x in (14,208) for y in (11,117))<2.5
    if not (center or corner):return
    ticks=[]
    for t in range(lo,b):
        sides=[[p for p in frames[t][key] if p[3] in (1,3,4)] for key in ("team","other")]
        if min(map(len,sides))<(3 if center else 4):continue
        if center:
            if not any(distance(p[1:3],(111,64))<2 for p in sides[0]+sides[1]):continue
            if not any(sum((p[1]-111)*sign>1 for p in sides[0])>=2 and
                       sum((p[1]-111)*sign < -1 for p in sides[1])>=2 for sign in (-1,1)):continue
        elif sum(abs(p[1]-ball[0])<30 and abs(p[2]-64)<31 for p in sides[0]+sides[1])<8:
            continue
        ticks.append(t)
    if len(ticks)>=max(6,.7*(b-lo)):
        return ("kickoff" if center else "corner",ticks)


def goal_area_hold(frames,a,b,points):
    """Require the same observed goal-area runner near both ball readings."""
    if not 20<=b-a<=48 or distance(points[a],points[b])>10:return
    if not any(all(abs(points[t][0]-goal)<15 and abs(points[t][1]-64)<18
                   for t in (a,b)) for goal in (14,208)):return
    choices=[]
    for key in ("team","other"):
        if any(len(frames[t][key])!=11 for t in range(a,b+1)):continue
        for k in range(11):
            path={t:frames[t][key][k] for t in range(a,b+1)}
            if any(distance(path[t][1:3],points[t])>4 for t in (a,b)):continue
            if min(distance(path[t][1:3],points[t]) for t in (a,b))>1.5:continue
            ticks=[t for t,p in path.items() if p[3] in (1,3,4)]
            if len(ticks)<.8*(b-a+1) or any(p[3]>=FORECAST for p in path.values()):continue
            if any(distance(p[1:3],points[a])>12 for p in path.values()):continue
            choices.append((key,k,ticks))
    if len(choices)==1:return choices[0]


def reject_restart_detours(frames,stats):
    """A stationary thrower can disambiguate brief excursions away from the line."""
    for lo,hi in shots(frames,True):
        for edge in (11,117):
            starts=[t for t in range(lo,hi) if frames[t]["ball"]
                    and frames[t]["ball"][2] in (1,3,4)
                    and abs(frames[t]["ball"][1]-edge)<4]
            for a,b in zip(starts,starts[1:]):
                if not 15<=b-a<=60:continue
                points={t:frames[t]["ball"][:2] for t in (a,b)}
                if distance(points[a],points[b])>6:continue
                obs=[t for t in range(a+1,b) if frames[t]["ball"] and frames[t]["ball"][2]!=2]
                if not obs or len(obs)>.25*(b-a):continue
                if any(abs(frames[t]["ball"][1]-edge)<14 for t in obs):continue
                held=touchline_hold(frames,a,b,points)
                if not held or len(held[2])<8:continue
                for t in range(a+1,b):
                    frames[t]["ball"]=None
                    if "other_view" in frames[t]:frames[t]["other_view"].pop("ball",None)
                stats["restart_outliers"]+=len(obs)


def goal_line_support(path,assigned,lo,hi):
    """Track a stationary goal-line position only while the team remains visible."""
    out={}
    if not path:return out
    seq=sorted(path)
    for step in (1,-1):
        for a in seq:
            if a+step in path:continue
            p=path[a][1:3]
            if min(distance(p,(x,64)) for x in (14,208))>5:continue
            history=[a-j*step for j in range(4)]
            if any(u not in path or path[u][3] not in (1,3,4)
                   or distance(p,path[u][1:3])>1.8 for u in history):continue
            sparse=0
            for dt in range(1,31):
                t=a+dt*step
                if not lo<=t<hi or t in path:break
                peers=[q[t][1:3] for q in assigned if t in q and q[t][3] in (1,3,4)]
                if any(distance(p,q)<5 for q in peers):break
                # A brief dip in team visibility need not invalidate later
                # evidence in the same shot. Leave those sparse ticks unknown.
                if len(peers)<4:
                    sparse+=1
                    if sparse>2:break
                    continue
                sparse=0
                if t not in out or dt<abs(t-out[t][1][0]):out[t]=(p,history)
    return out


def complete(frames,radar=None,scene=None):
    """Append anonymous overlay positions and retain their exact provenance."""
    stats=Counter()
    if scene is not None and scene.pitch_cues:
        from .pitch_cues import discard_transition
        discard_transition(frames,scene.pitch_cues,shots)
    for key in ("team","other"):
        rows=[f[key].copy() for f in frames]
        full=[t for t,row in enumerate(rows) if len(row)==11 and frames[t]["live"]]
        if not full:
            continue
        models=fit(frames,key,stats)
        for lo,hi in shots(frames):
            pivot=max(range(lo,hi),key=lambda t:len(rows[t]))
            seed=nearest(full,pivot)
            assigned=assign(rows,lo,hi,seed)
            for k,path in enumerate(assigned):
                kept=consistent(path)
                stats[key+"_rejected"]+=len(path)-len(kept)
                assigned[k]=kept
            dots=None if radar is None else radar[key]
            recover_fragments(assigned,dots,lo,hi,stats)
            recover(assigned,rows,lo,hi,dots,stats)
            for path in assigned:
                # The final assignment can split an upstream interpolation.
                # Reconstruct it again unless both readings stayed in this slot.
                for t,p in list(path.items()):
                    if p[3]!=2:continue
                    ends=p[5:] or frames[t]["supports"][key].get(str(p[0]),[])
                    if len(ends)!=2 or any(u not in path or path[u][3]==2 for u in ends):
                        del path[t]
            paths=[(sorted(path),{t:p[1:3] for t,p in path.items()}) for path in assigned]
            for t in range(lo,hi):
                frames[t][key]=[]
            for k,(times,points) in enumerate(paths):
                goal_support=goal_line_support(assigned[k],assigned,lo,hi)
                for t in range(lo,hi):
                    if t in points:
                        p=assigned[k][t]
                        frames[t][key].append(p[:5] if p[0]<=-200 else p)
                        if p[0]<=-200:
                            frames[t]["supports"][key][str(p[0])]=p[5:]
                        continue
                    if times:
                        xy,state,anchors=predict((times,points),t,neighbors=paths,models=models)
                        if state==REFERENCE and t in goal_support:
                            xy,anchors=goal_support[t]
                            state=FORECAST
                            frames[t].setdefault("goal_line",{}).setdefault(key,[]).append(k)
                            stats[key+"_goal_line"]+=1
                        elif len(anchors)==4:
                            obs=[assigned[k][j] for j in anchors]
                            if any(p[3]==2 or p[0]!=obs[0][0] or p[4]!=obs[0][4] for p in obs):
                                xy,state,anchors=predict((times,points),t,neighbors=paths)
                            else:
                                stats[key+"_learned"]+=1
                    else:
                        xy,state,anchors=rows[seed][k][1:3],REFERENCE,[seed]
                    f=frames[t]
                    marker=-100-k
                    f[key].append([marker,*xy,state,lo])
                    f["supports"][key][str(marker)]=anchors
                bound_edges(frames,lo,hi,key,k,times,2.4)
    reject_restart_detours(frames,stats)
    original={t:f["ball"][:2] for t,f in enumerate(frames) if f["live"] and f["ball"]}
    known=sorted(original)
    if known:
        models=fit(frames,"ball",stats)
        for lo,hi in shots(frames,True):
            times=[t for t in range(lo,hi) if t in original]
            points={t:original[t] for t in times}
            holds={}
            resets={}
            setup=restart_setup(frames,lo,times[0],points) if times else None
            if setup:
                kind,ticks=setup
                for t in range(lo,times[0]):
                    holds[t]=([111,64] if kind=="kickoff" else points[times[0]],[times[0]])
                    frames[t]["restart"]=[kind,ticks]
                stats["ball_"+kind]+=times[0]-lo
            for a,b in zip(times,times[1:]):
                # The last in-play touch can precede a stationary corner setup
                # without a broadcast cut. Allow time to reach the corner.
                if 12<=b-a<=48 and min(distance(points[b],(x,y)) for x in (14,208) for y in (11,117))<2.5:
                    start=a+max(1,int(np.ceil(distance(points[a],points[b])/5)))
                    setup=restart_setup(frames,start,b,points)
                    if setup:
                        for t in range(a+1,b):
                            if t<start:
                                resets[t]=(between(points[a],points[b],(t-a)/(start-a)),[a,b])
                                continue
                            holds[t]=(points[b],[b])
                            frames[t]["restart"]=["corner",setup[1]]
                            stats["ball_corner"]+=1
                        continue
                runner=goal_area_hold(frames,a,b,points)
                if runner:
                    key,k,ticks=runner
                    for t in range(a+1,b):
                        holds[t]=(frames[t][key][k][1:3],[a,b])
                        frames[t]["goal_area"]=[key,k,ticks]
                    stats["ball_goal_area"]+=b-a-1
                    continue
                detection=touchline_hold(frames,a,b,points)
                if not detection:continue
                key,k,ticks,xy=detection
                for t in range(a+1,b):
                    p=xy
                    if t<ticks[0]:
                        p=between(points[a],xy,(t-a)/(ticks[0]-a))
                    elif t>ticks[-1]:
                        p=between(xy,points[b],(t-ticks[-1])/(b-ticks[-1]))
                    holds[t]=(p,[a,b])
                    frames[t]["touchline"]=[key,k,ticks]
                    stats["ball_touchline"]+=1
            long_bridges={t:(a,b) for a,b in zip(times,times[1:])
                          if b-a>19 and supported_corridor(frames,a,b,points)
                          for t in range(a+1,b)}
            reference=nearest(known,(lo+hi-1)/2) if not times else None
            for t in range(lo,hi):
                if t in points:
                    continue
                if t in resets:
                    xy,anchors=resets[t]
                    state=REFERENCE
                elif t in holds:
                    xy,anchors=holds[t]
                    state=FORECAST
                elif t in long_bridges:
                    a,b=long_bridges[t]
                    xy=between(points[a],points[b],(t-a)/(b-a))
                    state,anchors=BRIDGE,[a,b]
                    stats["ball_corridor"]+=1
                elif times:
                    xy,state,anchors=predict((times,points),t,True,models=models)
                    if state==REFERENCE:
                        supported=carrier(frames,t,anchors[0],points)
                        if supported:
                            xy,state,anchors=supported
                            stats["ball_runner"]+=1
                    elif len(anchors)==4:
                        if any(frames[j]["ball"][2]==2 for j in anchors):
                            xy,state,anchors=predict((times,points),t,True)
                        else:
                            stats["ball_learned"]+=1
                else:
                    a=reference
                    xy,state,anchors=original[a],REFERENCE,[a]
                frames[t]["ball"]=[*xy,state]
                frames[t]["supports"]["ball"]=anchors
            bound_edges(frames,lo,hi,"ball",None,times,7.35)
        # A stopped clock can be followed by a restart anywhere. Never use
        # a forecast across that boundary to explain a conflicting observation.
        for t in range(1,len(frames)):
            a,b=frames[t-1:t+1]
            if not (a["live"] and b["live"]) or b["cut"]:continue
            if not (a.get("stop") or b.get("stop")):continue
            if distance(a["ball"],b["ball"])>7.4:
                for f in (a,b):
                    if f["ball"][2]==FORECAST:
                        f["ball"][2]=REFERENCE
    from .path_completion import refine
    refine(frames,stats,shots)
    if scene is not None and scene.pitch_cues:
        from .pitch_cues import observe
        observe(frames,scene.model,scene.pitch_cues,stats,shots,scene.ball_peaks)
    for f in frames:
        if not f["live"]:
            continue
        pts=f["team"]+f["other"]
        for key in ("team","other"):
            for p in f[key]:
                if p[3]>=BRIDGE:stats[key+"_"+str(p[3])]+=1
        if f["ball"] and f["ball"][2]>=BRIDGE:stats["ball_"+str(f["ball"][2])]+=1
        if len(pts)==22 and f["ball"]:
            states=[p[3] for p in pts]+[f["ball"][2]]
            stats["display_complete"]+=1
            stats["without_reference"]+=REFERENCE not in states
            stats["without_forecast_or_reference"]+=max(states)<FORECAST
            stats["references"]+=states.count(REFERENCE)
    return stats
