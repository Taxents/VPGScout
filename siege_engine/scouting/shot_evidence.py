"""Cross-check a controlled strike against the original camera exposures.

A 6 Hz run can end before the keeper or goal line is visible. The observed
contact, its incoming control and its departing trajectory can still be
verified independently. The launch reader has no goal or save inputs.
"""
from __future__ import annotations

import numpy as np

from ..tracking.ball import ground
from . import contact_motion, goal_motion, optical_attempts, optical_release, strikes


def contested(w,t,j):
    """The launch frame and a competing boot both lie in a contested cluster."""
    trace=w.trace
    if trace is None or trace.contested is None:
        return False
    q=5*t+2
    close=slice(q-1,q+5)
    rival=(trace.owner[close]>=0)&(trace.owner[close]!=j)
    return bool(trace.contested[q] and np.any(rival & trace.contested[close]))


def observed_kick(w,spell,intent,sign,*,source=None,view=None):
    """Corroborate a fast strike from a distinct prior boot and seven camera rays."""
    t,j=spell.last,spell.slot
    trace=w.trace
    if source is None:
        source=w.obs if w.obs is not None else getattr(trace,"peaks",None)
    if view is None:
        view=w.optical
    centre=5*t+2
    if (source is None or view is None or trace is None or spell.strength<2
            or t<2 or t+2>=w.n or not w.continuous(t-1,t+2)
            or not w.direct[t,j] or not w.direct[t,22] or w.no_ground[t]
            or not w.sign(t,j//11)==sign or not sign
            or intent.speed<17. or abs(intent.aim-34.)>3.66):
        return
    scope=slice(centre-3,centre+7)
    if (not np.any(trace.owner[scope]==j) or np.any((trace.owner[scope]>=0)&(trace.owner[scope]!=j))
            or trace.contested is not None and np.any(trace.contested[scope])
            or not np.isfinite(view.times[scope]).all()
            or not np.array_equal(trace.timestamps[scope],view.times[scope])
            or not abs(view.times[centre]-w.seconds[t])<=.012):
        return
    q,k=np.nonzero(view.quality[centre-2:centre+3]>=.55)
    q+=centre-2
    leg=contact_motion._leg(view,q,k,1)
    proofs=[]
    for z in np.flatnonzero(leg.good):
        f,r=int(q[z]),int(k[z])
        if (view.group[f]!=view.group[f+6] or not leg.hits[z].all()
                or not leg.error[z]<.50):
            continue
        frames=np.arange(f,f+7)
        path=tuple(zip(map(int,frames),map(int,np.r_[r,leg.rays[z]])))
        departure=optical_release._departure(view,path,sign)
        if (not departure or not contact_motion._camera_progress(source,path)
                or not goal_motion._registered(source,view,frames)):
            continue
        velocity,error=departure
        speed=np.hypot(*velocity)
        origin=view.floor[f,r]
        goal=105. if sign>0 else 0.
        aim=origin[1]+(goal-origin[0])*velocity[1]/velocity[0]
        if (not .74*intent.speed<=speed<=1.35*intent.speed or abs(aim-34.)>3.66
                or sign*velocity@intent.velocity<.94*speed*intent.speed
                or np.hypot(*(origin-w.xy[t,22]))>1.3
                or not optical_release._lane(w,t,j,origin,velocity,goal)):
            continue
        prior=optical_release._prior(w,source,view,f,j,origin,speed)
        if prior is None:
            continue
        boot=strikes.boot_on_path(w.track,view,source,f+6,path,j//11,trace)
        if boot is None:
            continue
        u,i=boot
        foot=ground(contact_motion.exposure_feet(source,u,view.legacy)[i,:2],view.pose[u])
        distance=goal_motion._distance(w.xy[u//5,:22]-foot)
        distance[~w.physical[u//5,:22]]=np.inf
        if (distance.argmin()!=j or not distance[j]<1.4 or not w.direct[u//5,j]
                or prior[0]>=u-1 or not view.group[prior[0]]==view.group[u]):
            continue
        proofs.append(dict(prior=prior,boot=boot,path=path,
                           speed=round(float(speed),2),aim=round(float(aim),2),
                           held_error=round(float(leg.error[z]),3),residual=round(error,3)))
    if proofs and len({p["boot"] for p in proofs})==1:
        return min(proofs,key=lambda p:p["held_error"])


def ruled_out(w,t,end):
    """Only a complete sequence of observed changes excludes a further goal."""
    return optical_attempts.ledger(w.finishes,w.score,w.orientation) and not any(
        t-8<=m["at"]<=end+10 for m in w.finishes)
