"""Spatial context, restricted to available observations in FC Clubs.

Distances use the same nominal 105 by 68 pitch as the tracking viewer.
Reach envelopes are sensitivity tests. They do not model user inputs,
body orientation, pass assistance, animation locks or time to wind up.
"""
from collections import Counter
import numpy as np
from .scouting_actions import position,xy,boundary,SIDES,DIRECT
from .scouting_space import direction


# Sensitivity settings bracket common ground transfers and outfield movement
# in the development games. They are intentionally fixed before evaluating
# another match. No observed outcome sets its own decision-time parameters.
SLOW_PASS=12.
FAST_PASS=19.
# Regress an inertial lead from the preceding 0.5 s of motion. Radii
# bracket the 70th and 95th percentiles of residual displacement on
# stable fragments from Casa Pia and Mindset. See scouting_reach_eval.
HORIZONS=(0.,1/6,2/6,.5,4/6,5/6,1.,1.5,2.,2.5,3.,3.2)
LEAD=(0.,.14,.275,.395,.51,.605,.70,.925,1.09,1.21,1.295,1.33)
COMPACT=(0.,.74,1.24,1.84,2.49,3.20,3.93,6.26,8.72,11.09,13.27,14.18)
EXPANDED=(0.,1.30,2.12,3.15,4.25,5.40,6.54,10.01,13.4,16.71,19.91,21.21)


def lane_envelope(origin,targets,defenders,velocity,errors,runner=None):
    """Minimum reach slack over a straight pass, evaluated every ~0.6-1.6 m.

    Start 2 m from the carrier so the lane test does not double count
    close pressure. Test both a favourable and an unfavourable scenario.
    End at the teammate's present position, never a future reception.
    """
    targets=np.asarray(targets,float)
    if not len(targets):return []
    origin=np.asarray(origin,float)
    defenders=np.asarray(defenders,float)
    speed=np.asarray(velocity,float)
    radius=np.asarray(errors,float)
    if (defenders.shape!=(11,2) or speed.shape!=defenders.shape or radius.shape!=(11,)
        or not np.isfinite(np.r_[targets,defenders,speed]).all()):
        raise ValueError("invalid defender observations")
    delta=targets-origin
    length=np.linalg.norm(delta,axis=1)
    if np.any((length<5)|(length>38)):raise ValueError("outside ground-pass range")
    if runner is not None:
        runner=np.asarray(runner,float)
        if runner.shape!=targets.shape or not np.isfinite(runner).all():
            raise ValueError("invalid run estimate")
    playable=np.ones(len(targets),bool)
    def margin(pass_speed):
        aim=targets
        offsets=delta
        reach=length
        if runner is not None:
            for _ in range(3):
                flight=reach/pass_speed
                aim=targets+runner*np.interp(flight,HORIZONS,LEAD)[:,None]
                offsets=aim-origin
                reach=np.linalg.norm(offsets,axis=1)
            playable[:]&=((aim[:,0]>0)&(aim[:,0]<105)&(aim[:,1]>0)&(aim[:,1]<68)
                          &(reach>=5)&(reach<=38))
        m=2+(reach[:,None]-2)*np.linspace(0,1,25)
        points=origin+offsets[:,None,:]*(m/np.maximum(reach[:,None],1e-6))[:,:,None]
        separation=points[:,:,None,:]-defenders[None,None,:,:]
        dt=m/pass_speed
        lead=np.interp(dt,HORIZONS,LEAD)[:,:,None,None]*speed[None,None,:,:]
        gap=np.linalg.norm(separation-lead,axis=-1)
        narrow=np.interp(dt,HORIZONS,COMPACT)
        wide=np.interp(dt,HORIZONS,EXPANDED)
        # Also challenge the empirical result with an abrupt change of
        # heading after a short reaction delay. Neither assumption wins
        # by default when a defender is already moving away.
        early=np.minimum(dt,.1)[:,:,None,None]*speed[None,None,:,:]
        late=np.minimum(dt,.32)[:,:,None,None]*speed[None,None,:,:]
        aggressive=np.linalg.norm(separation-early,axis=-1)-np.maximum(0.,dt-.1)[:,:,None]*9.6
        delayed=np.linalg.norm(separation-late,axis=-1)-np.maximum(0.,dt-.32)[:,:,None]*7.4
        return (np.minimum((gap-wide[:,:,None]).min(1),aggressive.min(1))-.68-radius,
                np.maximum((gap-narrow[:,:,None]).min(1),delayed.min(1))-.68+radius)
    bounds=[margin(v) for v in (SLOW_PASS,15.,FAST_PASS)]
    worst=np.minimum.reduce([w for w,_ in bounds])
    best=np.maximum.reduce([b for _,b in bounds])
    result=[]
    for i,(w,b) in enumerate(zip(worst,best)):
        lo,hi=float(w.min()),float(b.min())
        room=float(np.linalg.norm(defenders-targets[i],axis=1).min())
        kind="clear" if lo>.25 else "screened" if hi<-.25 else "sensitive"
        if not playable[i]:kind="outside"
        defender=int((w if kind=="clear" else b).argmin())
        # All other opponents must leave the route open in every tested
        # scenario before one defender can be called the sole screen.
        residual=float(np.min(np.delete(w,defender)))
        result.append(dict(state=kind,lo=round(lo,1),hi=round(hi,1),room=round(room,1),
                           reference=defender,sole_screen=bool(kind=="screened" and residual>.25),
                           other_margin=round(residual,1)))
    return result


def period_directions(sign,segment):
    """Resolve the attacking direction across a shot, including its start.

    Pressure can drive both sides into the same six-yard area. The shape
    in that instant cannot reveal who is attacking. Use the other end of
    this uninterrupted passage as well, withholding on conflicting votes.
    """
    result=np.array(sign,dtype=np.int8,copy=True)
    if not len(result):return result
    splits=np.r_[0,np.flatnonzero(np.diff(segment)!=0)+1,len(segment)]
    for a,b in zip(splits,splits[1:]):
        if segment[a]<0:continue
        raw=sign[a:b]
        stamps=np.flatnonzero(raw)
        if len(stamps)<6:continue
        unknown=np.flatnonzero(raw==0)
        lo=np.searchsorted(stamps,unknown-90)
        hi=np.searchsorted(stamps,unknown+90,side="right")
        counts=np.r_[0,np.cumsum(raw[stamps])]
        votes=counts[hi]-counts[lo]
        ok=(hi-lo>=6)&(np.abs(votes)==hi-lo)
        result[a+unknown[ok]]=np.sign(votes[ok])
    return result


class Pitch:
    def __init__(self,frames,control,fragments):
        n=len(frames)
        self.frames=frames
        self.xy=np.full((n,22,2),np.nan)
        self.ball=np.full((n,2),np.nan)
        self.status=np.full((n,22),7,dtype=np.int8)
        self.segment=np.full(n,-1,dtype=int)
        self.track=np.full((n,22),-1,dtype=int)
        self.sign=np.zeros(n,dtype=np.int8)
        for i,(a,b,k) in enumerate(fragments):self.track[a:b,k]=i
        segment=-1
        for a,b,state in control["states"]:
            if a==0 or self.segment[a-1]<0 or frames[a].get("cut"):segment+=1
            self.segment[a:b]=segment
        for t,f in enumerate(frames):
            if self.segment[t]<0:continue
            if boundary(f):raise ValueError("restart in control states")
            self.xy[t]=[position(f,k) for k in range(22)]
            self.ball[t]=xy(f["ball"])
            self.status[t]=[p[3] for side in SIDES for p in f[side]]
            for k in f.get("track_dispute",()):self.status[t,k]=7
            self.sign[t]=direction(f,0) or 0
        self.direct=np.isin(self.status,DIRECT)
        self.known=self.status!=7
        self.velocity=np.zeros((n,22,2))
        self.speed_ok=np.zeros((n,22),bool)
        # Direction and velocity for decisions use the current and previous
        # observations only. The underlying offline tracker remains smoothed.
        for t in range(n):
            if self.segment[t]<0:continue
            if t>=3 and self.segment[t-3]==self.segment[t]:
                ok=(self.track[t]>=0)&(self.track[t]==self.track[t-3])
                v=(self.xy[t]-self.xy[t-3])*2
                ok&=np.linalg.norm(v,axis=1)<11.
                self.velocity[t,ok]=v[ok]
                self.speed_ok[t]=ok
        self.sign=period_directions(self.sign,self.segment)

    def sign_for(self,t,side):
        return int(self.sign[t])*(1-2*side)

    def oriented(self,t,side):
        sign=self.sign_for(t,side)
        if not sign:return
        return self.xy[t] if sign>0 else np.array([105.,68.])-self.xy[t]

    def continuous(self,a,b):
        return 0<=a<=b<len(self.segment) and self.segment[a]>=0 and self.segment[a]==self.segment[b]

    def connected(self,a,b,k):
        return (self.continuous(a,b) and self.track[a,k]>=0 and self.track[a,k]==self.track[b,k])

    def pressure(self,t,k):
        if not self.direct[t,k]:return
        base=(1-k//11)*11
        sl=slice(base,base+11)
        gap=np.linalg.norm(self.xy[t,sl]-self.xy[t,k],axis=1)
        near=np.argsort(gap)
        i=int(near[0])
        if not self.direct[t,base+i] or not self.known[t,sl].all():return
        # A nearby measured defender establishes pressure. Claiming space
        # also requires that another opponent could not be hidden nearby.
        possible=(~self.direct[t,sl]) & (gap<max(7.,gap[i]+3.))
        if possible.any():return
        j=base+i
        closing=None
        if self.speed_ok[t,k] and self.speed_ok[t,j]:
            closing=round(float((np.linalg.norm(self.xy[t-3,k]-self.xy[t-3,j])-gap[i])*2),1)
        from .scouting_press import geometry
        return dict(nearest=j,metres=round(float(gap[i]),1),closing=closing,
                    nearby=int((gap<5.).sum()),state="tight" if gap[i]<=3 else "near" if gap[i]<6 else "space",
                    **geometry(self,t,k,j,float(gap[i]),closing))

    def options(self,t,k):
        side=k//11
        sign=self.sign_for(t,side)
        if not sign or not self.direct[t,k] or self.frames[t]["ball"][2] not in DIRECT:return None
        origin=self.ball[t]
        if np.linalg.norm(origin-self.xy[t,k])>2.2:return None
        base=(1-side)*11
        rivals=slice(base,base+11)
        if not self.direct[t,rivals].all():return None
        points=self.oriented(t,side)
        offs=max(52.5,sorted(points[rivals,0])[-2],origin[0] if sign==1 else 105-origin[0])
        targets=[]
        for j in range(side*11,side*11+11):
            if j==k or not self.direct[t,j]:continue
            length=np.linalg.norm(self.xy[t,j]-origin)
            if not 5<=length<=38 or points[j,0]>offs-1.2 and points[j,0]>51.3:continue
            targets.append(j)
        errors=np.where(self.status[t,rivals]==4,.75,1.3)+np.where(self.speed_ok[t,rivals],0.,2.5)
        tests=lane_envelope(origin,self.xy[t,targets],self.xy[t,rivals],self.velocity[t,rivals],errors)
        moving=[i for i,j in enumerate(targets) if self.speed_ok[t,j]
                and np.linalg.norm(self.velocity[t,j])>=3]
        if moving:
            slots=[targets[i] for i in moving]
            tests_run=lane_envelope(origin,self.xy[t,slots],self.xy[t,rivals],
                                    self.velocity[t,rivals],errors,self.velocity[t,slots])
            for i,run in zip(moving,tests_run,strict=True):
                tests[i]["lead"]=run["state"]
                if tests[i]["sole_screen"] and (not run["sole_screen"]
                          or run["reference"]!=tests[i]["reference"]):
                    tests[i]["sole_screen"]=False
        return [dict(row,slot=j,reference=base+row["reference"],
                     progress=round(float(points[j,0]-points[k,0]),1),
                     width=round(float(points[j,1]),1)) for j,row in zip(targets,tests,strict=True)]

    def shape(self,t,side):
        points=self.oriented(t,side)
        if points is None:return
        sl=slice(side*11,side*11+11)
        if not self.direct[t,sl].all():return
        group=points[sl]
        order=np.argsort(group[:,0])
        if group[order[1],0]-group[order[0],0]<4:return
        line=group[order[1:4]]
        mids=group[order[4:8]]
        return dict(deepest=side*11+int(order[0]),depth=round(float(group[order[0],0]),1),
                    line=round(float(line[0,0]),1),span=round(float(np.ptp(line[:,1])),1),
                    gap=round(float(np.min(mids[:,0])-np.max(line[:,0])),1),
                    width=round(float(np.ptp(group[order[1:],1])),1),
                    length=round(float(np.ptp(group[order[1:],0])),1))


def count_bounds(spells):
    """Sensitivity to unresolved endings among eligible observed starts only."""
    types=Counter(s["outcome"] for s in spells if s["grade"]!="possible")
    lost=types["change"]
    resolved=lost+types["transfer"]
    unknown=types["unresolved"]+types["end"]
    total=resolved+unknown
    return dict(observed=total,lost=lost,resolved=resolved,unknown=unknown,
                fraction=round(lost/resolved,3) if resolved else None,
                bounds=[round(lost/total,3),round((lost+unknown)/total,3)] if total else None,
                uncertain=sum(s["grade"]=="possible" for s in spells))
