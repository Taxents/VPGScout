"""Settle a witnessed strike from the immediately following dead-ball setup.

A score total, a stationary bright spot or a pause in play cannot supply an
attempt. The camera must actually show the same-end setup on the original
clock. The corner flag and the penalty spot are common persistent false balls.
A corner needs an independent taker and both teams in the box. A goal kick
needs a measured run-up to a stationary ball, then a witnessed departure.
"""
from __future__ import annotations

import numpy as np

from ..tracking.ball import ground
from . import contact_motion, goal_motion


def _distance(v):
    return np.sqrt(np.sum(v*v,axis=-1))


def _boots(source,view,frames,point,radius):
    touches = []
    for q in frames:
        players = contact_motion.exposure_feet(source,q,view.legacy)
        if players is None:
            continue
        feet = ground(players[:,:2],view.pose[q])
        near = (players[:,3]>=.55) & (players[:,2]>14) & (_distance(feet-point)<radius)
        if near.sum()==1:
            touches.append((int(q),int(near.argmax())))
    return touches


def _corner(w,source,view,ticks,frames,site,side):
    if not goal_motion._registered(source,view,frames):
        return
    close = w.direct[ticks,:22] & (abs(w.xy[ticks,:22,0]-site[0])<21.)
    teams = close.reshape(len(ticks),2,11).sum(2)
    packed = (teams.min(1)>=3) & (teams.sum(1)>=9)
    if packed.sum()<max(5,.70*len(ticks)):
        return
    if view.legacy:
        data = source.radar[frames]
        samples = frames//5
    else:
        data = source.radar[ticks]
        samples = ticks
    xy = goal_motion._radar_xy(view,data,samples)
    near = _distance(xy-site)<2.45
    good = near & (data[:,:,2+side]>=160) & (data[:,:,2+(1-side)]<115)
    boots = _boots(source,view,frames,site,2.50)
    if (len(boots)<2 or boots[-1][0]-boots[0][0]<3
            or np.any(near & (data[:,:,2+(1-side)]>=155))
            or len(np.unique(samples[good.any(1)]))<4):
        return
    return dict(kind="corner",taker_ticks=list(map(int,np.unique(samples[good.any(1)]))),
                boot=boots,packed=int(packed.sum()))


def _goal_kick(w,source,view,ticks,frames,site,centre):
    if (len(ticks)<11 or view.times[frames[-1]]-view.times[frames[0]]<1.6
            or _distance(site-centre)>1.05):
        return
    stable = w.direct[ticks,22] & (_distance(w.xy[ticks,22]-centre)<.95)
    gap = _distance(w.xy[ticks,:22]-centre)
    clear = np.min(np.where(w.physical[ticks,:22],gap,np.inf),axis=1)>2.25
    if (stable.sum()<.5*len(ticks) or (stable & clear).sum()<7
            or w.direct[ticks,:22].sum(1).mean()<10):
        return
    # Long static holds can have too few measured matching central bodies
    # for global pose verification. Require local camera and HUD movement.
    if view.legacy:
        readings = source.radar[frames]
        stamps = frames//5
    else:
        readings = source.radar[ticks]
        stamps = ticks
    grid = goal_motion._radar_xy(view,readings,stamps)
    witness = (_distance(grid-site)<2.8) & (readings[:,:,4]>=160)
    if len(np.unique(stamps[witness.any(1)]))<3:
        return
    end = int(ticks[-1])
    extra = np.arange(frames[-1]+1,min(5*end+10,len(view.times)))
    extra = extra[view.group[extra]==view.group[frames[0]]]
    touched = _boots(source,view,np.r_[frames[-20:],extra],centre,1.55)
    gate = slice(end-4,end+2)
    feet = _distance(w.xy[gate,:22]-centre)
    if (len(touched)<2 or touched[-1][0]<frames[-1]-8
            or not (w.direct[gate,:22] & (feet<1.7)).any()):
        return
    # Do not infer the result from a frozen broadcast or a lone HUD icon.
    for u in range(end+1,min(end+7,w.n-1)):
        if not w.continuous(end,u+1) or not w.direct[u:u+2,22].all():
            continue
        pair = w.xy[u:u+2,22]-centre
        dist = _distance(pair)
        if not (1.1<dist[0]<6. and dist[0]+.65<dist[1]<11.
                and (pair[1,0] if site[0]<52.5 else -pair[1,0])>1.3):
            continue
        q = np.array([5*u+2,5*u+7])
        if view.group[q[-1]]!=view.group[frames[0]]:
            return
        d = _distance(view.floor[q]-w.xy[u:u+2,22,None])
        if not np.all(((d<1.1) & (view.quality[q]>.58)).any(1)):
            continue
        return dict(kind="goal_kick",boot=touched,departure=[u,u+1],
                    ball_ticks=list(map(int,np.unique(stamps[witness.any(1)]))))


def evidence(w,start,end,side,*,source=None,view=None):
    """Return post-launch evidence alone, without changing any player or path."""
    if source is None:
        source = w.obs if w.obs is not None else getattr(w.trace,"peaks",None)
    if view is None:
        view = w.optical
    if source is None or view is None or not 0<=start<end<w.n or side not in (0,1):
        return
    sign = w.sign(start,side)
    if (not sign or not w.continuous(start,end)
            or any(start-6<=f["at"]<=end+60 for f in w.finishes)):
        return
    stamps = np.arange(5*end+12,min(5*(end+53),len(view.times)))
    if len(stamps)<25:
        return
    ticks = stamps//5
    valid = ((w.groups[ticks]==w.groups[end]) & (w.identity.direction[ticks]==w.identity.direction[start])
             & view.radar_ok[ticks] & ~w.blocked[ticks])
    if valid.sum()<25:
        return
    sites = np.array([[5.5,24.84],[5.5,43.16],[0.,0.],[0.,68.]])
    if sign>0:
        sites[:,0] = 105.-sites[:,0]
    accepted = []
    for order,site in enumerate(sites):
        d = _distance(view.floor[stamps]-site)
        present = (view.quality[stamps]>=.57) & (d<1.6) & valid[:,None]
        rows = np.flatnonzero(present.any(1))
        if len(rows)<25:
            continue
        breaks = (np.diff(rows)>3) | (np.diff(view.group[stamps[rows]])!=0)
        for group in np.split(rows,np.flatnonzero(breaks)+1):
            if len(group)<25 or len(group)<.82*(group[-1]-group[0]+1):
                continue
            frames = stamps[group]
            time = view.times[frames]
            held = np.unique(frames//5)
            first,last = int(held[0]),int(held[-1])
            # A missing pose between the shot and the set piece is normal
            # on a camera change. The presentation clock must still be
            # uninterrupted across the whole interval.
            bridge = view.times[5*start+2:frames[-1]+1]
            if (not np.isfinite(time).all() or not .8<=time[-1]-time[0]<=8.6
                    or not np.isfinite(bridge).all() or np.any(np.diff(bridge)<.013)
                    or np.any(np.diff(bridge)>.060)
                    or not 3<=first-end<=30 or not w.continuous(start,last)
                    or np.any(w.contact[end+1:last+1]>=0)
                    or not np.isfinite(view.times[5*held+2]).all()
                    or not np.isfinite(w.seconds[held]).all()
                    or np.any(np.abs(view.times[5*held+2]-w.seconds[held])>.012)
                    or np.any(np.diff(time)<.013) or np.any(np.diff(time)>.105)):
                continue
            peak = np.where(present[group],view.quality[frames],0.).argmax(1)
            position = view.floor[frames,peak]
            centre = np.median(position,axis=0)
            scatter = _distance(position-centre)
            if (scatter.mean()>.26 or np.percentile(scatter,95)>.62
                    or view.quality[frames,peak].mean()<.65):
                continue
            if order>=2:
                proof = _corner(w,source,view,held,frames,site,side)
            else:
                proof = _goal_kick(w,source,view,held,frames,site,centre)
            if proof is not None:
                proof.update(first=first,last=last,site=site.tolist(),exposures=len(frames),
                             camera=[int(frames[0]),int(frames[-1])],
                             scatter=round(float(scatter.mean()),3))
                accepted.append(proof)
    if len(accepted)==1:
        return accepted[0]
