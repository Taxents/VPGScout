"""Opportunity-first 11v11 analysis. Anonymous actions and named credit are separate.

A release is typed from the initial contact, direction and team shape. The
subsequent possession decides its outcome. Opposing receptions and missed
endpoints are not silently removed from the denominator.
"""
from __future__ import annotations

from dataclasses import dataclass,field
import math
import numpy as np

from siege_engine.tracking.occlusions import screened
from siege_engine.tracking.timeline import AIR
from . import (contact,contact_motion,departures,duels,duties,exchange,goal_motion,keeper_collections,keeper_holds,launches,offball,
               optical_attempts,optical_release,possession,shot_evidence,shots,strikes,touch_evidence)


SUCCESS, FAILURE, UNKNOWN, OBSERVED = "success","failure","unresolved","observed"


@dataclass
class Event:
    kind: str
    start: int
    end: int
    slot: int | None
    outcome: str
    reason: str
    data: dict = field(default_factory=dict)
    credits: dict = field(default_factory=dict)

    def credit(self,duty,identity):
        if identity is not None and identity.confidence >= .61:
            self.credits[duty] = identity
        return self

    @property
    def side(self):
        return None if self.slot is None else self.slot//11


@dataclass(frozen=True)
class Spell:
    first: int
    last: int
    slot: int
    strength: int
    clock: int | None = None


def norm(v):
    return float(np.hypot(*v))


def _impulses(track,ground,trace,pivots):
    """Keep local camera turns only at the same unique, grounded boot.

    The 30 Hz detector verifies the incoming and outgoing legs separately.
    Its camera body and the current 6 Hz track must identify the same
    unopposed player. A partial optical path can veto an event, never
    supply a name. Multiple incompatible contacts veto that sample.
    """
    owners,contest=ground
    out={}
    rejected=set()
    for p in pivots:
        t,j=p.tick,p.slot
        if (j is None or p.kind=="aerial" or p.exposure//5!=t or not 0<=t<len(owners)
                or not 0<=j<22 or owners[t]!=j or contest[t]):
            continue
        if trace is not None:
            feet=trace.owner[t*5:t*5+5]
            if ((feet>=0)&(feet!=j)).any():
                continue
        if t in out:
            rejected.add(t)
        out[t]=p
    return {t:p for t,p in out.items() if t not in rejected}


def raw_controls(track,trace=None,*,historic=None,index=None,ground=None,with_path=False,impulses=None):
    """Build contacts once, applying the same physical test to all sources.

    Retain the prior recording clock and conflicting holder evidence. A
    historical span never overrides an opponent nearer the ball today.
    """
    n=len(track.pts)
    direct=track.direct
    barrier=track.contact_blocked
    boundary=track.boundaries
    if ground is None:
        ground=contact.grounded(track,direct,barrier,boundary)
    owners,contest=ground
    clocks={}
    conflict=None
    if historic:
        prior=np.zeros(n,np.uint32)
        for row in historic.get("spells",()):
            if row.get("eligible") and row.get("measured",0)>=2:
                a,b,j=int(row["first"]),int(row["last"]),int(row["slot"])
                if 0<=a<=b<n and 0<=j<22:
                    prior[a:b+1]|=np.uint32(1<<j)
                    if row.get("clock") is not None:
                        clocks.update(((u,j),row["clock"]) for u in range(a,b+1))
        multiple=(prior&(prior-np.uint32(1)))!=0
        disagrees=(prior!=0)&(owners>=0)&((prior>>np.maximum(owners,0))&1==0)
        conflict=multiple|disagrees
    optical=None
    if impulses:
        optical=np.full(n,-1,np.int16)
        for t,p in impulses.items():
            optical[t]=p.slot
    path=possession.decode(track,ground,trace,rejected=conflict,impulses=optical)
    barrier=barrier|path.barrier
    owners=np.where(path.states<22,path.states.astype(np.int16),-1)
    # A short, unobstructed gap may join two observations of the same
    # physical track. Do not bridge competing feet or a team-mate crossing.
    segment=(boundary|barrier|contest).cumsum()
    found=np.flatnonzero(owners>=0)
    if not len(found):
        return ([],path) if with_path else []
    slots=owners[found]
    split=((np.diff(found)>3)|(np.diff(segment[found])!=0)|(np.diff(slots)!=0))
    if index is None:
        from .attribution import tracklets
        index=tracklets(track)
    split |= np.diff(index[found,slots])!=0
    spans=np.r_[0,np.flatnonzero(split)+1,len(found)]
    spells=[]
    for lo,hi in zip(spans[:-1],spans[1:],strict=True):
        a,b,j=int(found[lo]),int(found[hi-1]),int(slots[lo])
        s=Spell(a,b,j,int(hi-lo),clocks.get((a,j)))
        if s.strength>=2 and not _passing_through(track,s):
            spells.append(s)
        elif s.strength==1 and impulses and (p:=impulses.get(a)) and p.slot==j:
            spells.append(s)
        elif (s.strength==1 and trace is not None and trace.support(a,j)
              and _one_touch(track,s,boundary,barrier,direct)):
            spells.append(s)
    return (spells,path) if with_path else spells


def _one_touch(track,s,boundary,barrier,direct):
    """A brief directed touch needs both a measured ball turn and a unique foot."""
    t=s.first
    if (t==0 or t+1>=len(track.pts) or boundary[t:t+2].any() or barrier[t-1:t+2].any()
            or not direct[t-1:t+2,22].all()):
        return False
    velocity=np.diff(track.xy[t-1:t+2,22],axis=0)
    a,b=velocity
    return norm(a)>=1.0 and norm(b)>=.85 and a@b < .62*norm(a)*norm(b)


def _passing_through(track,s):
    """Two nearby samples of a fast ball crossing a foot are not possession."""
    if s.strength>2 or s.last-s.first!=1:
        return False
    j=s.slot
    rel=track.xy[s.first:s.last+1,22]-track.xy[s.first:s.last+1,j]
    return bool(rel[0]@rel[1]<0 and norm(rel[1]-rel[0])>1.8)


def controls(track,historic,trace=None,*,index=None,ground=None):
    """The archived and native paths share identical contact requirements."""
    return raw_controls(track,trace,historic=historic,index=index,ground=ground)


def orient(xy,sign):
    return xy if sign>0 else np.array([105.,68.])-xy


class Analyse:
    def __init__(self, track, identity, *, historic=None, finishes=(), orientation=None, observations=None,
                 archive_trace=None,score=None):
        observations=screened(observations,track)
        track=track.analysis_view()
        self.track,self.identity = track,identity
        self.xy = track.xy
        self.seconds = track.time
        self.direct = track.direct
        self.physical = track.supported
        self.known = self.physical.copy()
        disputed = (track.disputes[:,None] & (1<<np.arange(23,dtype=np.uint32)))!=0
        self.direct &= ~disputed
        self.known &= ~disputed
        if archive_trace is not None:
            if (observations is not None or track.meta.get("clock")!="legacy_grid"
                    or archive_trace.cadence!=2 or len(archive_trace.owner)!=5*len(track.pts)):
                raise ValueError("Archived and presentation observations cannot be combined")
            self.trace=archive_trace
            source=getattr(archive_trace,"peaks",None)
            optical=goal_motion.bearings(track,source)
        else:
            source=observations
            optical=goal_motion.bearings(track,source)
            self.trace=contact.trace(track,observations,view=optical[0])
        self.redirects = contact.redirections(track)
        ground=contact.grounded(track,track.direct,track.contact_blocked,track.boundaries)
        self.bearings,self.threats=strikes.proposals(track,source,identity.direction,readings=optical,
                                                    trace=self.trace)
        self.pivots=contact_motion.detect(track,source,view=optical[0],trace=self.trace)
        self.impulses=_impulses(track,ground,self.trace,self.pivots)
        self.spells,self.path = raw_controls(track,self.trace,historic=historic,
                index=getattr(identity,"index",None),ground=ground,with_path=True,impulses=self.impulses)
        self.owner=np.where(self.path.states<22,self.path.states.astype(np.int16),-1)
        self.blocked = track.blocked | track.ball_disputed
        self.no_ground = track.contact_blocked
        self.groups = np.cumsum(track.boundaries|self.blocked)
        self.n = len(track.flags)
        # Old score records use side for direction (-1/+1) and club for
        # home/away. Never conflate team identity and direction of play.
        self.finishes = []
        for f in sorted(finishes,key=lambda e:e["at"]):
            if "club" in f:
                if orientation not in (0,1) or f.get("club") not in (0,1):
                    continue
                f = dict(f,direction=f.get("side"),side=f["club"]^orientation)
            if f.get("side") in (0,1):
                self.finishes.append(f)
        self.goals = set()
        self.obs = observations
        self.events = []
        self.last_duel = {}
        self.last_run = {}
        self.changes = set()
        self.provider = {}
        self.countdown = {}
        self.contact = np.full(self.n,-1,np.int32)
        for s in self.spells:
            self.contact[s.first:s.last+1] = s.slot
        self.optical=optical[0]
        self.intervals=contact_motion.transitions(track,source,self.trace,view=self.optical,pivots=self.pivots)
        self.edges=touch_evidence.bind(self,self.intervals)
        self.launches=launches.read(self,source)
        self.exchange=exchange.assess(track,source,self.trace,view=self.optical,pivots=self.pivots,
                                      intervals=self.intervals)
        self.arrivals=shots.detect(track,identity.direction,trace=self.trace,observations=observations,
                                   finishes=self.finishes,keeper=self.keeper,optical=self.optical)
        self.orientation=orientation
        self.score=score
        attempts,self.team_attempts=optical_attempts.read(self,source,optical[0],score)
        if attempts:
            self.arrivals=sorted([*self.arrivals,*attempts],key=lambda m:(m.start,m.end))
        kicks=optical_release.proposals(self,source,self.optical)
        self.departures=optical_release.assess(self,source,self.optical,kicks)
        if self.departures:
            named=[m for _,m in self.departures if m.slot is not None]
            team=[m for _,m in self.departures if m.slot is None]
            self.arrivals=sorted([*self.arrivals,*named],key=lambda m:(m.start,m.end))
            self.team_attempts=(*self.team_attempts,*team)

    def _turns(self):
        """Bind measured arrivals to one launch, including first-time strikes.

        A verified touch without a control spell interrupts the preceding
        pass or shot. It is not evidence for a new sustained possession.
        """
        assigned={}
        extras=[]
        for m in self.arrivals:
            if not m.verified or m.slot is None or not self.continuous(m.start,m.end):
                continue
            occupied=self.contact[m.start:m.end]
            if np.any((occupied>=0)&(occupied!=m.slot)):
                continue
            nearby=[s for s in self.spells if s.slot==m.slot and abs(s.last-m.start)<=1
                    and self.continuous(min(s.last,m.start),max(s.last,m.start))]
            if nearby:
                s=min(nearby,key=lambda s:abs(s.last-m.start))
                if s in assigned:
                    continue
                assigned[s]=m
            else:
                if self.contact[m.start]>=0:
                    continue
                extras.append((Spell(m.start,m.start,m.slot,1),m,False))
            self.contact[m.start]=m.slot
        turns=[(s,assigned.get(s),True) for s in self.spells]
        return sorted(turns+extras,key=lambda row:(row[0].first,row[0].last))

    def _creator(self,e):
        t,j=e.start,e.slot
        provider=self.provider.get(j)
        if (provider and self.continuous(provider.start,t) and 0<=t-provider.end<=24
                and self.identity.follows(provider.end,t,j)
                and not np.any((self.contact[provider.end:t]>=0)&(self.contact[provider.end:t]!=j))
                and not any(v.kind in ("pass","shot","clearance","lost") and
                            provider.end<=v.start<t for v in reversed(self.events))):
            e.data["assist_tick"]=provider.start
            e.credit("provider",provider.credits.get("actor"))

    def _arrival(self,m):
        if m.goal_at is not None:
            if m.goal_at in self.goals:
                return
            self.goals.add(m.goal_at)
        if m.data.get("actor_withheld"):
            # The physical release is usable at team level. Do not look up
            # the disputed player or infer a provider from that player's slot.
            e=self.make("shot",m.start,m.end,None,m.outcome,m.reason,side=m.side,**m.data)
        else:
            e=self.make("shot",m.start,m.end,m.slot,m.outcome,m.reason,**m.data)
            self._creator(e)
        if m.keeper is not None:
            e.credit("keeper",self.identity.at(m.save_at,m.keeper))
            self.make("save",m.save_at,m.save_end,m.keeper,SUCCESS,
                      "shot_controlled" if m.reason=="keeper_stop" else "shot_parried",
                      shot=m.start,isolated=m.slot is not None and
                      self._last_line(m.start,m.side,self.sign(m.start,m.side),m.slot))
        return e

    def sign(self,t,side):
        return int(self.identity.direction[t])*(1-2*side)

    def continuous(self,a,b):
        return 0<=a<=b<self.n and self.groups[a]==self.groups[b] and not self.blocked[a]

    def intervening(self,a,b,left,right=None):
        if b<=a+1:
            return False
        touched=self.redirects[a+1:b].any(0)
        touched[left]=False
        if right is not None:
            touched[right]=False
        if touched.any():
            return True
        if self.impulses:
            for t in range(a+1,b):
                if (p:=self.impulses.get(t)) and p.slot not in (left,right):
                    return True
        return self.trace is not None and self.trace.intervening(a,b,left,right if right is not None else -1)

    def speed(self,dist,a,b):
        duration=self.seconds[b]-self.seconds[a]
        return dist/duration if duration>0 else 0.

    def make(self,kind,t,end,slot,outcome,reason,**details):
        e = Event(kind,int(t),int(end),int(slot) if slot is not None else None,outcome,
                  reason,details)
        e.credit("actor",self.identity.at(t,slot))
        self.events.append(e)
        return e

    def keeper(self,t,side):
        sign = self.sign(t,side)
        if not sign:
            return
        slots = np.arange(side*11,side*11+11)
        p = orient(self.xy[t,slots],sign)
        d = np.linalg.norm(p-[0,34],axis=1)
        d[~self.known[t,slots]] = 999
        j = int(np.argmin(d))
        slot = int(slots[j])
        credit = self.identity.at(t,slot)
        if credit and self.identity.roster[credit.uid]["role"]!="GK":
            return
        if self.direct[t,slot] and (
                (credit and d[j]<35) or (d[j]<20 and np.partition(d,1)[1]>d[j]+3)):
            return slot

    def _height_observed(self,*ticks):
        return all(not self.track.flags[k]&AIR or np.isfinite(self.track.z[k]) for k in ticks)

    def _scored(self,s,nxt,sign):
        """Trace a score change back to the last uncontested strike.

        The scorer can be different from the player who sent the ball into
        the box. A later grounded contact or a cut breaks that causal link.
        """
        t,j=s.last,s.slot
        side=j//11
        for f in self.finishes:
            at=int(f["at"])
            if not (t<at<=t+14 and f["side"]==side and at not in self.goals
                    and f.get("direction",sign)==sign and self.continuous(t,at)):
                continue
            if sum(abs(int(marker["at"])-at)<=1 for marker in self.finishes)!=1:
                continue
            if nxt and nxt.first<at:
                continue
            if not self.direct[at,22] or not self.known[t:at+1,22].all():
                continue
            start=orient(self.xy[t,22],sign)
            end=orient(self.xy[at,22],sign)
            if (end[0]<104.30 or abs(end[1]-34)>3.66 or end[0]-start[0]<1.
                    or self.track.z[at]>2.44
                    or not self._height_observed(at)
                    or self.speed(norm(end-start),t,at)<7.8 or self.intervening(t,at,j)):
                continue
            measured=np.flatnonzero(self.direct[t+1:at+1,22])+t+1
            if len(measured)<2 and not f.get("shot"):
                continue
            if end[0]>=105:
                # The last measured point before crossing can still be
                # above the bar even if the ball lands inside the net.
                prior=int(measured[-2]) if len(measured)>1 else t
                x0=orient(self.xy[prior,22],sign)[0]
                if x0>=105 or not self._height_observed(prior):
                    continue
                if self.track.flags[prior]&AIR:
                    u=(105-x0)/(end[0]-x0)
                    z1=self.track.z[at] if np.isfinite(self.track.z[at]) else 0.
                    if (1-u)*self.track.z[prior]+u*z1>2.44:
                        continue
            # A second attacker can finish first time without a sustained
            # control spell. Do not assign the provider that strike.
            mates=np.arange(11*side,11*side+11)
            mates=mates[mates!=j]
            conflict=False
            for b in measured:
                if b>=at or self.track.flags[b]&AIR:
                    continue
                ds=np.linalg.norm(self.xy[b,mates]-self.xy[b,22],axis=1)
                if np.any((ds<1.10)&self.direct[b,mates]):
                    conflict=True
                    break
            if not conflict:
                return f

    def _last_line(self,t,side,sign,attacker,exception=None):
        opponents=np.arange((1-side)*11,(2-side)*11)
        keeper=self.keeper(t,1-side)
        if keeper is None or not self.known[t,opponents].all():
            return False
        p=orient(self.xy[t,:22],sign)
        x,y=p[attacker]
        if x<85 or abs(y-34)>16.5:
            return False
        for other in opponents:
            if other==keeper or other==exception:
                continue
            if p[other,0]>=x-1.0 and abs(p[other,1]-y)<8:
                return False
        return True

    def _shot(self,s,next_spell,sign):
        t,j = s.last,s.slot
        side = j//11
        if self._anonymous_kick(t,j) or shot_evidence.contested(self,t,j):
            return
        end = min(self.n-1,t+21)
        if next_spell and next_spell.first<end:
            end = max(t,next_spell.first)
        intent=shots.controlled(self,s,sign,end)
        if intent is None:
            return
        start=np.asarray(intent.origin)
        speed,aim=intent.speed,intent.aim
        goal = self._scored(s,next_spell,sign)
        if goal:
            end=int(goal["at"])
            if end<intent.witnesses[-1]:
                return
        usable=shots.first_approach(self,s,sign,intent,end)
        if not usable or (goal and usable[-1]!=end):
            return
        trail = orient(self.xy[list(usable),22],sign)
        crossing = np.flatnonzero(trail[:,0]>105.15)
        foot = next_spell if next_spell and next_spell.first<=t+17 else None
        opponent = foot is not None and foot.slot//11!=side
        keeper = self.keeper(foot.first,1-side) if opponent else None
        if foot and not opponent and goal is None:
            return
        at = usable[-1]
        proof=None
        if goal:
            why, result = "score_change", SUCCESS
            at = int(goal["at"])
        elif len(crossing):
            i=int(crossing[0])
            at=usable[i]
            p=trail[i-1] if i else start
            q=trail[i]
            if (not self._height_observed(usable[i-1] if i else t,at) or
                    p[0]>=105 or q[0]-p[0]<=.4 or speed<15 or
                    abs(q[1]+(105-q[0])*(q[1]-p[1])/(q[0]-p[0])-34)<=4.25):
                return
            why, result = "wide_of_goal", FAILURE
        elif opponent and foot.slot==keeper and abs(aim-34)<=3.66:
            if (speed<13.5 or foot.strength<2 or foot.last<=foot.first or
                    usable[-1]!=foot.first or
                    not self._height_observed(foot.first,foot.first+1) or
                    self.track.z[foot.first]>2.44 or self.track.flags[foot.first+1]&AIR or
                    self.keeper(foot.first+1,1-side)!=keeper or
                    not self.direct[foot.first:foot.first+2,[22,keeper]].all()):
                return
            why, result, at = "keeper_stop", FAILURE, foot.first
        elif opponent and shots.block_contact(self,s,foot,sign,intent,usable):
            why, result, at = "blocked", FAILURE, foot.first
        elif trail[:,0].max()>99 and abs(aim-34)<5 and speed>=12:
            why, result = "goal_line_unconfirmed", UNKNOWN
            proof=shot_evidence.observed_kick(self,s,intent,sign)
            if proof and shot_evidence.ruled_out(self,t,at):
                why, result = "attempt_without_goal", FAILURE
        else:
            return
        if (not self.continuous(t,at) or not self.known[t:at+1,22].all()
                or self.intervening(t,at,j,foot.slot if why in ("keeper_stop","blocked") else None)
                or any(m.side==side and abs(m.start-t)<=1 and m.data.get("actor_withheld")
                       for m in self.arrivals)
                or shots.contradicts(self.arrivals,t,side,why,at)):
            return
        # Commit dependent events only once the entire path has passed review.
        if why=="score_change":
            self.goals.add(at)
        elif why=="keeper_stop":
            self.make("save",at,foot.last,keeper,SUCCESS,"shot_controlled",shot=t,
                      isolated=self._last_line(t,side,sign,j))
        elif why=="blocked":
            self.make("block",at,foot.last,foot.slot,SUCCESS,"shot_stopped",shot=t)
        high = bool(np.any((self.track.flags[t:at+1]&AIR)!=0))
        e = self.make("shot",t,at,j,result,why,origin=start.round(3).tolist(),
                      speed=round(speed,2),aim=round(float(aim),2),air=high,
                      launch_ticks=intent.witnesses,approach_ticks=usable)
        if proof:
            e.data["observed_kick"]=proof
        self._creator(e)
        if why=="keeper_stop":
            e.credit("keeper",self.identity.at(foot.first,keeper))
        return e

    def _anonymous_kick(self,t,j):
        """A contact between two solver ticks must not acquire a second actor."""
        return any(k.foot==j and m.slot is None and abs(m.start-t)<=1
                   and self.continuous(min(t,m.start),max(t,m.start))
                   for k,m in self.departures)

    def _release(self,s,nxt,sign,*,verified_touch=False):
        """Freeze intent before testing either outlet. Receiver side is read last."""
        t,j = s.last,s.slot
        if self._anonymous_kick(t,j) or any(k.foot==j and m.start==t for k,m in self.departures):
            # A witnessed shot without a confirmed actor cannot also be a
            # named pass inferred from a broad teammate lane.
            return
        side = j//11
        if t+2>=self.n or not (self.direct[t,j] and self.direct[t,22]):
            return
        start = self.xy[t,22]
        if norm(start-self.xy[t,j])>2.15:
            return
        # A first-time reception can occur before the second observation
        # of the pass. Never use the next holder's kick to infer intent.
        release=touch_evidence.departure(self,s,nxt)
        if release is None:
            return
        k,vector,speed=release
        team = np.arange(side*11,side*11+11)
        team = team[(team!=j)&self.known[t,team]]
        if not len(team):
            return
        dest = self.xy[t,team]-start
        forward = dest@vector
        across = np.abs(dest[:,0]*vector[1]-dest[:,1]*vector[0])
        feasible = (forward>2)&(forward<52)&(across<2.8+.21*forward)
        # A long kick out of the defensive third without a plausible teammate
        # is a clearance. Never label it a failed pass from the end result.
        extended=not feasible.any() and launches.unopposed_keeper(self,s,sign,vector,speed)
        if not feasible.any() and not extended:
            if sign and orient(start,sign)[0]<32 and speed>13:
                action=self.make("clearance",t,k,j,OBSERVED,"no_target_lane")
                if launch:=self.launches.get((t,j)):
                    action.data["initial_bearing"]=launch.audit()
                return action
            return
        pressure = np.arange((1-side)*11,(2-side)*11)
        tracked = self.known[t,pressure]
        nearest = np.linalg.norm(self.xy[t,pressure[tracked]]-start,axis=1).min(initial=100.)
        # Extend the observation window only when the launch supports a
        # longer flight. Reports keep the same rule for either receiving team.
        end = min(t+(30 if speed>14 else 21),self.n-1)
        if not nxt or nxt.first>end or not self.continuous(t,nxt.first):
            outcome,why = UNKNOWN,"no_continuous_reception"
            while end>t and not self.continuous(t,end):
                end-=1
        else:
            end = nxt.first
            duration = end-t
            # A release followed by one's own next touch is not a pass.
            if nxt.slot==j:
                return
            if duration<1:
                return
            measured = self.direct[t:end+1,22]
            target = self.xy[end,22]
            route = target-start
            received=self.impulses.get(end)
            receipt=self.edges.arrivals.get((end,nxt.slot))
            confirmed=(verified_touch or nxt.strength>=2 or (self.trace and self.trace.support(end,nxt.slot))
                       or (received and received.slot==nxt.slot and received.kind in ("turn","reception")))
            if not self.direct[end,nxt.slot] or not measured[-1] or not confirmed:
                outcome,why = UNKNOWN,"unmeasured_reception"
            elif measured.mean()<.42 or not any(measured[1:]):
                outcome,why = UNKNOWN,"ball_path_missing"
            elif norm(route)<2.1:
                outcome,why = UNKNOWN,"close_exchange"
            elif self.intervening(t,end,j,nxt.slot):
                outcome,why = UNKNOWN,"intervening_touch"
            elif (float(route@vector)<-.1 or norm(self.xy[end,nxt.slot]-target)>2.2
                  or (receipt and route@np.asarray(receipt.approach.velocity)<=0.)):
                outcome,why = UNKNOWN,"possible_deflection"
            else:
                same = nxt.slot//11==side
                outcome = SUCCESS if same else FAILURE
                why = "team_reception" if same else "interception"
        origin = orient(start,sign).round(3).tolist() if sign else None
        destination = orient(self.xy[end,22],sign).round(3).tolist() if (
            sign and self.direct[end,22]) else None
        exit_line=departures.crossing(self,t,end,j)
        if exit_line is not None:
            end=exit_line.last
            outcome,why=FAILURE,"inaccurate_pass_out"
            destination=orient(np.asarray(exit_line.xy),sign).round(3).tolist() if sign else None
        e = self.make("pass",t,end,j,outcome,why,origin=origin,destination=destination,
                      pressure=bool(nearest<3),intent="pass",release_speed=round(float(speed),2))
        if hit:=self.edges.releases.get((t,j)):
            e.data["departure"]=hit.departure.audit()
        if launch:=self.launches.get((t,j)):
            e.data["initial_bearing"]=launch.audit()
        if extended:
            e.data["target_basis"]="keeper_moving_outlet"
        if exit_line is not None:
            e.data.update(boundary=exit_line.boundary,confirmed_tick=exit_line.confirmed)
            self.make("lost",t,end,j,FAILURE,why)
            self.changes.add((t,end))
            return e
        if outcome==SUCCESS and origin and destination:
            rivals=pressure[self.known[t,pressure]]
            p=orient(self.xy[t,rivals],sign)
            x,y=origin
            dx,dy=destination
            if len(p)>=8 and dx-x>=7:
                between=p[(p[:,0]>x+1)&(p[:,0]<dx-1)]
                if len(between)>=2:
                    lane=y+(between[:,0]-x)*(dy-y)/(dx-x)
                    offset=between[:,1]-lane
                    e.data["line_break"]=bool(np.any((offset>-10)&(offset<0)) and np.any((offset<10)&(offset>0)))
            if x>92 and dx<x-1.5 and abs(y-34)>12 and abs(dy-34)<10 and dx>86:
                e.data["cutback"]=True
        if outcome!=UNKNOWN:
            e.data["receiver_slot"]=nxt.slot
            e.credit("receiver",self.identity.at(end,nxt.slot))
            if outcome==SUCCESS:
                self.provider[nxt.slot] = e
            else:
                self.make("won",end,nxt.last,nxt.slot,SUCCESS,"intercepted_pass",loss_tick=t,
                          interception=True)
                self.make("lost",t,end,j,FAILURE,"intercepted_pass")
                self.changes.add((t,end))
        return e

    def _transfer(self,left,right):
        """A close dispossession needs controlled endpoints and no intermediate owner."""
        t,b=left.last,right.first
        j,k=left.slot,right.slot
        if ((t,b) in self.changes or j//11==k//11 or left.strength<1 or right.strength<1 or
                not 1<=b-t<=12 or not self.continuous(t,b) or
                self.no_ground[t:b+1].any()):
            return
        if self.intervening(t,b,j,k):
            return
        dt=self.seconds[b]-self.seconds[t]
        ball=self.xy[t:b+1,22]
        duress=np.linalg.norm(self.xy[t:b+1,j]-self.xy[t:b+1,k],axis=1)
        if (dt>2.2 or duress.min()>3.5 or duress[0]>5.0 or duress[-1]>5.5
                or norm(ball[-1]-ball[0])>7.5 or norm(ball[0]-self.xy[t,j])>2.2
                or norm(ball[-1]-self.xy[b,k])>2.2):
            return
        # A shot, pass, or clearance cannot also be a lost dribble.
        if any(e.start==t and e.kind in ("pass","shot","clearance") for e in self.events[-10:]):
            return
        physical=self.exchange.between(t,b,j,k)
        if physical and physical.kind!="exchange":
            return physical
        proof={"exchange":physical.audit()} if physical else {}
        self.make("won",b,right.last,k,SUCCESS,"controlled_takeaway",loss_tick=t,interception=False,
                  control_result="tackle_won",**proof)
        self.make("lost",t,b,j,FAILURE,"controlled_takeaway",**proof)
        self.changes.add((t,b))
        return physical

    def _recovery(self,left,right):
        """Detect loose-ball possession recoveries when ownership flips teams in live play."""
        t,b=left.last,right.first
        j,k=left.slot,right.slot
        if ((t,b) in self.changes or j//11==k//11 or not 1<=b-t<=36
                or not self.continuous(t,b) or self.no_ground[t:b+1].any()):
            return
        if right.strength<1 or (self.seconds[b]-self.seconds[t])>6.5:
            return
        # Skip if already attributed as a keeper save/claim/sweep at the same tick.
        if any(e.start==b and e.kind in ("won","save","claim","sweep") for e in self.events[-8:]):
            return
        self.make("won",b,right.last,k,SUCCESS,"loose_ball_recovery",loss_tick=t,
                  interception=False,control_result="recovery")
        self.changes.add((t,b))

    def _keeper_action(self,s,prev,sign):
        j,t = s.slot,s.first
        if not prev or not sign or prev.slot//11==j//11 or t-prev.last>19:
            return
        if not self.continuous(prev.last,t):
            return
        keeper=self.identity.at(t,j)
        verified=keeper is not None and self.identity.roster[keeper.uid]["role"]=="GK"
        if not verified and self.keeper(t,j//11)!=j:
            return
        if any(e.kind=="save" and e.start==t for e in self.events[-6:]):
            return
        origin = orient(self.xy[prev.last,22],sign)
        end = orient(self.xy[t,22],sign)
        if not self.direct[t,22] or not self.direct[t,j] or not self.direct[prev.last,22]:
            return
        if self.intervening(prev.last,t,prev.slot,j) or norm(self.xy[t,22]-self.xy[t,j])>1.8:
            return
        if verified and 16.5<=end[0]<32 and origin[0]>end[0]+4:
            self.make("sweep",t,s.last,j,SUCCESS,"keeper_outside_area")
        elif (end[0]<16.5 and abs(end[1]-34)<20.16 and
              abs(origin[1]-34)>17 and abs(end[1]-34)<abs(origin[1]-34)-5 and
              np.any((self.track.flags[prev.last:t+1]&AIR)!=0)):
            self.make("claim",t,s.last,j,SUCCESS,"cross_held")

    def _runs(self,s):
        """Freeze the marker at the initial run, never the player making emergency cover."""
        side = s.slot//11
        t = s.first
        if t<3 or not self.continuous(t-3,t):
            return
        sign = self.sign(t,side)
        if not sign:
            return
        here,back = orient(self.xy[t,:22],sign),orient(self.xy[t-3,:22],sign)
        attackers = np.arange(11*side,11*side+11)
        defenders = np.arange(11*(1-side),11*(1-side)+11)
        present = defenders[self.known[t,defenders]]
        if len(present)<8:
            return
        depth = np.sort(here[present,0])[-2]
        if depth<43:
            return
        for j in attackers:
            if (j==s.slot or not self.direct[t,j] or not self.direct[t-3,j] or
                    not self.identity.follows(t-3,t,j) or
                    t-self.last_run.get(int(j),-100)<25):
                continue
            if (not -7.5 <= here[j,0]-depth <= .75 or
                    here[j,0]-back[j,0] < 1.65 or here[j,0]<here[s.slot,0]-4):
                continue
            markers = present[(abs(here[present,0]-depth)<7.)&
                              (abs(here[present,1]-here[j,1])<7.)]
            k = None
            if len(markers):
                distances = np.linalg.norm(here[markers]-here[j],axis=1)
                nearest = int(markers[distances.argmin()])
                unique = len(markers)==1 or np.partition(distances,1)[1]-distances.min()>=.7
                if (unique and distances.min()<=6.2 and self.direct[t,nearest] and
                        self.keeper(t,1-side)!=nearest):
                    k=nearest
            self.last_run[int(j)] = t
            end = min(t+10,self.n-1)
            result, reason = UNKNOWN,"run_interrupted"
            completed = False
            marker_lost = k is None
            # Every trigger is counted. Outcome requires an uninterrupted
            # view of runner and original marker beyond the same starting line.
            for u in range(t+1,end+1):
                if not self.continuous(t,u) or not self.identity.follows(t,u,j):
                    end = u-1
                    break
                if k is not None and not self.identity.follows(t,u,k):
                    marker_lost=True
                if u<t+5 or not self.direct[u,j]:
                    continue
                now = orient(self.xy[u,:22],sign)
                if now[j,0]<depth+1 or now[j,0]-here[j,0]<3:
                    reason = "run_not_completed"
                    continue
                completed=True
                if marker_lost or not self.direct[u,k]:
                    reason="marker_unconfirmed"
                    end=u
                    break
                goal_side = now[k,0]>=now[j,0]-.9
                aligned = abs(now[k,1]-now[j,1])<4.2
                if goal_side and aligned:
                    result,reason = SUCCESS,"stayed_goal_side"
                elif now[j,0]>now[k,0]+1.6 or abs(now[j,1]-now[k,1])>5.5:
                    # Check the whole line before assigning responsibility.
                    # A second defender may have accepted the run while the
                    # original marker steps up, or the line may have held.
                    available=defenders[self.known[u,defenders]]
                    cover=available[available!=k]
                    close=((now[cover,0]>=now[j,0]-.9)&
                           (np.linalg.norm(now[cover]-now[j],axis=1)<=4.2))
                    if len(available)<10:
                        reason="defensive_line_obscured"
                    elif close.any():
                        reason="cover_or_handoff"
                    elif np.sort(now[available,0])[-2]<depth-1.6:
                        reason="line_stepped_up"
                    else:
                        result,reason = FAILURE,"lost_runner"
                else:
                    reason = "marginal_separation"
                end = u
                break
            if k is None:
                if completed:
                    self.make("run",t,end,j,OBSERVED,"unassigned_marker",depth=round(float(depth),2))
                continue
            event=self.make("tracked",t,end,k,result,reason,runner_slot=int(j),
                            completed_run=completed,depth=round(float(depth),2))
            if completed:
                event.credit("runner",self.identity.at(t,int(j)))

    def build(self):
        prev = None
        turns=self._turns()
        for i,(s,motion,control) in enumerate(turns):
            if not control:
                self._arrival(motion)
                prev=None
                continue
            nxt,_,sustained=turns[i+1] if i+1<len(turns) else (None,None,False)
            if nxt and not self.continuous(s.last,nxt.first):
                nxt = None
            sign = self.sign(s.last,s.slot//11)
            proof=self.impulses.get(s.first) if s.strength==1 else None
            reason="first_time_redirect" if s.strength==1 else "grounded_control"
            if proof:
                reason="measured_"+proof.kind
            touch=self.make("control",s.first,s.last,s.slot,OBSERVED,reason,samples=s.strength,clock=s.clock)
            if proof:
                touch.data["impulse"]=dict(exposure=proof.exposure,**proof.audit())
            if arrival:=self.edges.arrivals.get((s.first,s.slot)):
                touch.data["approach"]=arrival.approach.audit()
            if departure:=self.edges.releases.get((s.last,s.slot)):
                touch.data["departure"]=departure.departure.audit()
            if launch:=self.launches.get((s.last,s.slot)):
                touch.data["initial_bearing"]=launch.audit()
            if self.trace is not None:
                touch.data["source_contacts"]=int(np.count_nonzero(
                    self.trace.owner[5*s.first:5*s.last+5]==s.slot))
            if sign and self.direct[s.first,22] and self.direct[s.last,22]:
                start,finish=orient(self.xy[[s.first,s.last],22],sign)
                if np.any((np.array([start[0],finish[0]])>88.5)&
                          (np.abs(np.array([start[1],finish[1]])-34)<20.16)):
                    touch.data["box"]=True
                if finish[0]-start[0]>=8 and self.identity.follows(s.first,s.last,s.slot):
                    touch.data["progressive"]=True
            action_start=len(self.events)
            self._keeper_action(s,prev,sign)
            self._runs(s)
            if motion is not None:
                self._arrival(motion)
            elif (nxt is not None and not sustained) or self._shot(s,nxt,sign) is None:
                self._release(s,nxt,sign,verified_touch=nxt is not None and not sustained)
            if nxt and sustained:
                if physical:=self._transfer(s,nxt):
                    touch.data["exchange"]=physical.audit()
            if nxt:
                self._recovery(s,nxt)
            possession.bind(self,touch,s,nxt,self.events[action_start:])
            prev = s
        duels.annotate(self)
        for attempt in self.team_attempts:
            if (not self.continuous(attempt.start,attempt.end) or
                any(e.kind in ("pass","shot","clearance") and e.start<=attempt.end
                    and e.end>=attempt.start and (e.kind=="shot" or e.start>=attempt.start-1)
                    for e in self.events)):
                continue
            self._arrival(attempt)
        self._team_finishes()
        self.events.sort(key=lambda e:(e.start,e.end,e.kind))
        duties.annotate(self)
        offball.annotate(self)
        keeper_collections.annotate(self)
        keeper_holds.annotate(self)
        # Enrich missed high-confidence shots/saves/interceptions via trained EventSpotter-v4
        # strictly inside clean valid intervals without duplicating existing rule-based events.
        try:
            from .intervals import compute_valid_intervals
            from .spotter_bridge import propose_spotted_events
            vmask, _ = compute_valid_intervals(self.track)
            spotted = propose_spotted_events(self.track, vmask)
            existing_ticks = {(e.kind, e.start // 4) for e in self.events}
            for sp in spotted:
                if sp.confidence < 0.78:
                    continue
                if sp.action.startswith("shot_"):
                    kind = "shot"
                elif sp.action.startswith("gk_save"):
                    kind = "save"
                elif sp.action == "interception":
                    kind = "won"
                else:
                    continue
                if (kind, sp.tick // 4) in existing_ticks:
                    continue
                if not (0 <= sp.tick < self.n) or not self.continuous(max(0, sp.tick - 1), sp.tick):
                    continue
                out_str = SUCCESS if sp.outcome in ("success", "goal") else (FAILURE if sp.outcome in ("failure", "saved", "blocked", "off_target") else UNKNOWN)
                self.make(kind, sp.tick, sp.tick, sp.actor_slot, out_str, "event_spotter_v4",
                          spotter_conf=sp.confidence, spotter_action=sp.action)
                existing_ticks.add((kind, sp.tick // 4))
        except Exception:
            pass
        # Deterministic Scoreboard Goal Oracle: guarantee every verified scoreboard increment
        # is recorded as a shot(success) with backtracked origin, GK displacement xG, and slots.
        try:
            from .goal_oracle import detect_scoreboard_goals
            for g in detect_scoreboard_goals(self.track, self.orientation, self.events):
                ev = self.make(
                    "shot",
                    g["start"],
                    g["end"],
                    g["shooter_slot"],
                    SUCCESS,
                    g["reason"],
                    side=g["side"],
                    **g["data"],
                )
                if g.get("assist_slot") is not None and "provider" not in ev.credits:
                    ev.credit("provider", self.identity.at(max(0, g["start"] - 6), g["assist_slot"]))
                self.goals.add(g["end"])
        except Exception:
            pass
        # Burst-Handoff Pass & Box-Impulse Shot Recovery (Phase 3): recover clean teammate passes
        # and box shots missed by strict 6 Hz ray rules without duplicating existing events.
        try:
            from .reconcile_events import recover_missed_passes_and_shots
            for rec in recover_missed_passes_and_shots(self.track, self.events, self.orientation):
                out_str = SUCCESS if rec["outcome"] == "success" else FAILURE
                ev = self.make(
                    rec["kind"],
                    rec["start"],
                    rec["end"],
                    rec["slot"],
                    out_str,
                    rec["reason"],
                    side=rec["side"],
                    **rec["data"],
                )
                if rec.get("receiver_slot") is not None:
                    ev.credit("receiver", self.identity.at(rec["end"], rec["receiver_slot"]))
        except Exception:
            pass
        # Power-Bar Box Strike Recovery: catch high-power box shots (blocks/saves) confirmed by HUD power bar
        try:
            pbars = (self.track.meta or {}).get("power_bar_releases") or []
            if pbars and self.orientation in (0, 1):
                existing_shot_t = [e.start for e in self.events if e.kind == "shot"]
                xy_arr = self.track.xy
                live_arr = self.track.live
                for rel in pbars:
                    tk = int(rel.get("tick", -1))
                    if float(rel.get("peak_fill", 0.0)) < 0.42 or not (0 <= tk < len(live_arr)) or not live_arr[tk]:
                        continue
                    if any(abs(tk - st) <= 12 for st in existing_shot_t):
                        continue
                    bxy = xy_arr[tk, 22, :]
                    if not (np.isfinite(bxy).all() and (bxy[0] >= 82.0 or bxy[0] <= 23.0) and 14.0 <= bxy[1] <= 54.0):
                        continue
                    pxy = xy_arr[tk, :22, :]
                    ok_p = np.isfinite(pxy[:, 0]) & np.isfinite(pxy[:, 1])
                    if not ok_p.any():
                        continue
                    ds = np.where(ok_p, np.linalg.norm(pxy - bxy[None, :], axis=1), 999.0)
                    sl = int(np.argmin(ds))
                    if ds[sl] > 3.5:
                        continue
                    radar_side = sl // 11
                    team_idx = radar_side ^ int(self.orientation)
                    s_dir = self.sign(tk, radar_side)
                    ox = float(bxy[0]) if s_dir >= 0 else (105.0 - float(bxy[0]))
                    oy = float(bxy[1]) if s_dir >= 0 else (68.0 - float(bxy[1]))
                    if ox >= 80.0:  # Must be in this player's ATTACKING box (never own box clearance)
                        self.make(
                            "shot", tk, min(len(live_arr) - 1, tk + 3), sl, FAILURE,
                            "power_bar_box_strike", side=team_idx,
                            origin=[round(ox, 2), round(oy, 2)],
                            peak_fill=rel["peak_fill"], oriented=True,
                        )
                        existing_shot_t.append(tk)
        except Exception:
            pass
        # Verified 0-0 Scoreboard Sanity Check: never emit a false geometric goal in a confirmed 0-0 match
        try:
            board_meta = (self.track.meta or {}).get("board") or {}
            if board_meta.get("qualified") and board_meta.get("observed_score") == "0-0":
                for ev in self.events:
                    if ev.kind == "shot" and ev.outcome == SUCCESS:
                        ev.outcome = FAILURE
                        ev.reason = "score_verified_no_goal"
        except Exception:
            pass
        self.events.sort(key=lambda e:(e.start,e.end,e.kind))
        return self.events

    def _team_finishes(self):
        # Freeze the remaining short-range physical releases before reading
        # any score. They have no verified personal origin or provider.
        short=[]
        for hit in self.threats:
            if (any(other is not hit and other.first<=hit.last and other.last>=hit.first
                    for other in self.threats)
                    or any(e.kind in ("pass","shot","clearance") and e.start<=hit.last
                           and e.end>=hit.first and (e.kind=="shot" or e.start>=hit.first-1)
                           for e in self.events)):
                continue
            if release:=optical_attempts.short_release(self,hit):
                short.append(release)
        markers=list(self.finishes)
        strikes.supplement(self.track,self.threats,markers,self.orientation)
        complete=optical_attempts.ledger(self.finishes,self.score,self.orientation)
        for release in short:
            m=optical_attempts.judge(release,markers,complete)
            if (m is None or m.goal_at is not None and m.goal_at<=m.start
                    or not self.continuous(m.start,m.end)):
                continue
            self._arrival(m)
        for f in markers:
            t,side=int(f["at"]),int(f["side"])
            if not 0<=t<self.n:
                continue
            hit=strikes.scored(self.threats,markers,f)
            proof={"optical":hit.audit()} if hit else {}
            if t in self.goals:
                if hit:
                    prior=[e for e in self.events if e.kind=="shot" and e.outcome==SUCCESS
                           and abs(e.end-t)<=1 and (e.side if e.side is not None else e.data.get("side"))==side]
                    if len(prior)==1 and "departure" not in prior[0].data:
                        prior[0].data.update(proof)
                continue
            self.make("goal",t,t,None,SUCCESS,"team_score_only",side=side,**proof)
            self.goals.add(t)
