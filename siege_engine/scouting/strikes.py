"""High-rate optical evidence evaluated before consulting a score change.

One incoming path can support a team attempt without identifying the person
who made the last contact. Never use a projected goal-line intersection as
a shot origin, a crossing, a player identity or a calibration sample.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import numpy as np

from ..tracking.ball import ground
from . import contact_motion, goal_motion


@dataclass(frozen=True, slots=True)
class Threat:
    side: int
    motion: goal_motion.Arrival
    path: tuple[tuple[int,int], ...]
    boot: tuple[int,int] | None
    gap: tuple[int,int] | None = None

    @property
    def first(self):
        return (self.boot[0] if self.boot else self.path[0][0])//5

    @property
    def last(self):
        return self.motion.end_tick

    def audit(self):
        m=self.motion
        return dict(clock="source_grid",references=self.path,contact=self.boot,
                    **({"bracket":self.gap} if self.gap else {}),
                    registered=m.registered,kind=m.kind,line_clear=m.line_clear,
                    line_y=[round(y,3) for y in m.line_y],uncertainty=round(m.line_error,3),
                    height_pairs=len(m.depth),after=m.after,
                    velocity=[round(v,3) for v in m.incoming])


def _distance(v):
    return np.sqrt(np.sum(v*v,axis=-1))


def _extend(view,m,*,seed=None):
    """Trace backwards over measured, in-order camera peaks, stopping at a turn."""
    path=list(m.references if seed is None else seed)
    a=path[0][0]
    for t in range(a-1,max(-1,a-45),-1):
        times=np.asarray([u for u,_ in path[:5]])
        distance=view.times[times[0]]-view.times[t]
        if view.group[t]!=view.group[a] or not .01<distance<=.087:
            break
        points=view.floor[times,[j for _,j in path[:5]]]
        dt=view.times[times]-view.times[times[0]]
        slope=dt@(points-points[0])/(dt@dt)
        if not 8.<=_distance(slope)<=52. or slope[0]*m.sign<2:
            break
        expected=points[0]-distance*slope
        score=view.quality[t]
        residual=_distance(view.floor[t]-expected)
        mask=(residual<.45+5.*distance)&(score>=.50)
        if not mask.any():
            continue
        merit=np.where(mask,score*np.exp(-.5*(residual/.44)**2),0.)
        j=int(np.argmax(merit))
        if np.any((merit>.72*merit[j])&(_distance(view.floor[t]-view.floor[t,j])>.75)):
            break
        path.insert(0,(t,j))
    return tuple(path)


def _straight(view,refs,at):
    """Fit a bearing on one side of an interruption in actual camera time."""
    tq,j=np.asarray(refs).T
    if len(tq)<6 or np.max(np.diff(tq))>2 or view.quality[tq,j].mean()<.72:
        return
    p=view.floor[tq,j]
    dt=view.times[tq]-at
    span=dt-dt.mean()
    den=span@span
    if den<=.006 or not np.isfinite(den):
        return
    velocity=span@(p-p.mean(0))/den
    centre=p.mean(0)-dt.mean()*velocity
    error=_distance(p-(centre+dt[:,None]*velocity))
    if error.max()>.58 or np.mean(error)>.30 or not 17.<=_distance(velocity)<47.:
        return
    return centre,velocity


def _bracket(track,source,view,m,path,side,trace):
    """Two independent measured segments can support a team-only release.

    Occlusion behind a defender occasionally costs exactly two camera
    exposures. Never infer a row for either. Require an attacking boot
    before the interruption, registration on both sides, compatible
    bearings and no competing contact, ray or timeline discontinuity.
    """
    right=path[0][0]
    left=right-3
    if (view is None or left<5 or m.kind!="near_line" or len(path)<6 or m.held_error>.36
            or view.group[left]!=view.group[right]
            or not .078<=view.times[right]-view.times[left]<=.112):
        return
    at=.5*(view.times[left]+view.times[right])
    post=_straight(view,path[:8],at)
    if post is None:
        return
    p,v=post
    distance=_distance(view.floor[left]-(p+v*(view.times[left]-at)))
    use=(view.quality[left]>=.65)&(distance<=.70)
    if use.sum()!=1:
        return
    first=(left,int(np.argmax(use)))
    extended=_extend(view,m,seed=(first,*path))
    earlier=extended[:-len(path)]
    if not 6<=len(earlier)<=28:
        return
    pre=_straight(view,earlier[-8:],at)
    if pre is None:
        return
    a,u=pre
    if (min(u[0]*m.sign,v[0]*m.sign)<11. or _distance(a-p)>.58 or _distance(u-v)>5.
            or not goal_motion._registered(source,view,np.array([i for i,_ in earlier]))):
        return
    # A strong incompatible ray in the same corridor is conflicting data,
    # even if it is too far from the fitted line to win a trajectory vote.
    middle=np.arange(left+1,right)
    centre=(a+p)/2+(view.times[middle,None]-at)*(u+v)/2
    if np.any((view.quality[middle]>=.57)&(_distance(view.floor[middle]-centre[:,None])<2.)):
        return
    index=np.arange(earlier[0][0],path[-1][0]+1)
    if trace is not None:
        if (trace.contested is not None and trace.contested[left:right+1].any()
                or (trace.owner[left:right+1]>=0).any()
                or trace.measured is not None and (trace.measured[left:right+1]>=0).any()):
            return
    if view.group[index[0]]!=view.group[index[-1]]:
        return
    boot=_boot(track,view,source,m,extended,side,trace=trace)
    if not boot or boot[0]>left-4:
        return
    return extended,boot,(left,right)


def _boot(track,view,source,m,path,side,trace=None):
    return boot_on_path(track,view,source,m.end_exposure,path,side,trace)


def boot_on_path(track,view,source,end_exposure,path,side,trace=None):
    """Require a measured body and attacking side at the start of the bearing.

    A ground ray close to a boot is not a measured launch position. The
    returned pair references a source exposure and body index, never a UID.
    """
    for pos,(q,j) in enumerate(path[:4]):
        if view.times[end_exposure]-view.times[q]<.15 or len(path)-pos<6:
            break
        feet=contact_motion.exposure_feet(source,q,view.legacy)
        if feet is None:
            continue
        length=feet[:,2]
        shift=(feet[:,:2]-source.ball[q,j,:2])/np.maximum(1,length[:,None])
        d=_distance(shift)
        d[(feet[:,3]<.55)|(length<14)|(length>95)]=np.inf
        index=int(d.argmin())
        if (d[index]>.67 or not -.24<=shift[index,1]<=.41
                or np.partition(d,1)[1]<d[index]+.11):
            continue
        world=ground(feet[index,:2],view.pose[q])
        if _distance(world-view.floor[q,j])>2.1:
            continue
        t=q//5
        dist=_distance(track.xy[t,:22]-world)
        dist[~track.supported[t,:22]]=np.inf
        k=int(dist.argmin())
        # A nearby rival or a disputed slot rules out a team launch.
        if (not track.direct[t,k] or (track.disputes[t]>>k)&1 or k//11!=side
                or not dist[k]<2. or np.partition(dist,1)[1]<dist[k]+.48):
            continue
        if not view.legacy and q%5!=2:
            # The supplementary crop must independently fit the two
            # ordinary body observations, the ball and the same slot.
            if (trace is None or trace.measured is None or trace.measured[q]!=k
                    or trace.readings.body[q]!=index or trace.readings.ray[q]!=j
                    or trace.contested[q] or trace.owner[q] not in (-1,k)):
                continue
        return int(q),index


def proposals(track,source,direction,*,readings=None,trace=None):
    """Read the camera and local team orientation without inspecting outcomes."""
    if source is None:
        return (),()
    view,arrivals=goal_motion.bearings(track,source) if readings is None else readings
    threats=[]
    for m in arrivals:
        if (not m.registered or m.samples<6 or m.held_error>.49
                or not 13.<=math.hypot(*m.incoming)<49. or m.incoming[0]*m.sign<10.
                or m.line_error>2. or m.end_time-m.start_time<.144):
            continue
        path=_extend(view,m)
        first,last=path[0][0]//5,m.end_tick
        sense=direction[first:last+1]
        if not len(sense) or not abs(sense[0])==1 or (sense!=sense[0]).any():
            continue
        side=int(sense[0]!=m.sign)
        boot=_boot(track,view,source,m,path,side,trace)
        gap=None
        if boot is None and (span:=_bracket(track,source,view,m,path,side,trace)):
            route,origin,bracket=span
            if (direction[route[0][0]//5:last+1]==sense[0]).all():
                path,boot,gap=route,origin,bracket
        threats.append(Threat(side,m,path,boot,gap))
    return arrivals,tuple(threats)


def _same(m,marker):
    return (abs(m.last-int(marker["at"]))<=1 and marker["side"]==m.side
            and marker.get("direction",m.motion.sign)==m.motion.sign)


def supplement(track,threats,markers,orientation):
    """Add a uniquely timed finish only when a qualified board corroborates it.

    A prior marker with the same displayed score always wins. A failed
    registration, two plausible sequences, or a changing broadcast clock
    leaves the evidence unbound.
    """
    board=track.meta.get("board",{})
    if (orientation not in (0,1) or not board.get("qualified") or board.get("clock_reset")
            or not threats):
        return
    changes=board.get("changes",[])
    for change in changes:
        score=change.get("score")
        if (not score or change.get("team") not in ("HOME","AWAY")
                or sum(other.get("score")==score for other in changes)!=1
                or any(f.get("display")==score for f in markers)):
            continue
        after=round(float(change["timestamp_s"])*6)
        side=orientation^int(change["team"]=="AWAY")
        possible=[m for m in threats if 0<=after-m.last<=96 and m.side==side]
        if len(possible)!=1:
            continue
        m=possible[0]
        goal=105. if m.motion.sign>0 else 0.
        if (m.motion.kind=="reversal" or abs(m.motion.end_xy[0]-goal)>2.1
                or any(abs(int(f["at"])-m.last)<=5 for f in markers)):
            continue
        # The board often appears after play has stopped. No other live
        # camera sequence may intervene before the newly observed score.
        if after>=len(track.pts) or np.any(track.boundaries[m.last+1:after+1]&
                                             track.live[m.last+1:after+1]):
            continue
        markers.append(dict(at=m.last,side=m.side,direction=m.motion.sign,
                            display=score,basis="score_and_bearing",read=after))


def scored(threats,markers,marker):
    """Join one pre-existing approach to one verified team score."""
    candidates=[m for m in threats if _same(m,marker)]
    if len(candidates)!=1:
        return
    hit=candidates[0]
    if (not marker.get("display") or sum(abs(int(f["at"])-hit.last)<=2 for f in markers)!=1
            or sum(f.get("display")==marker["display"] for f in markers)!=1
            or hit.motion.kind=="reversal" or marker.get("read",hit.last)<hit.last-1
            or hit.motion.sign*(hit.motion.end_xy[0]-(105. if hit.motion.sign>0 else 0.)) < -2.6):
        return
    return hit
