"""Confirm short ground links using the source exposures around a grid gap.

The endpoints must already be independent controlled touches. An estimated
ball only selects the search neighbourhood. This evidence can establish the
next holder or an isolated carry. It never writes a ball row, pass or ID.
"""
from __future__ import annotations

import numpy as np

from . import goal_motion, touch_evidence


def _norm(v):
    return np.sqrt(np.sum(v*v,axis=-1))


def _isolated(view,ticks,ball,j,k):
    # Do not let an occluded competing player disappear into the decision.
    other=np.setdiff1d(np.arange(22),[j,k],assume_unique=False)
    seen=view.physical[ticks[:,None],other]
    if (seen.sum(1)<len(other)-2).any():
        return False
    distances=_norm(view.xy[ticks[:,None],other]-ball[:,None])
    if (seen&(distances<2.35)).any() or ((~seen).any(0)&(seen&(distances<4.2)).any(0)).any():
        return False
    if j==k:
        gaps=_norm(view.xy[ticks,j]-ball)
        if (gaps>2.45).any() or (seen&(distances<gaps[:,None]+.75)).any():
            return False
    else:
        for runner,span in ((j,ticks[2:]),(k,ticks[:-2])):
            if (_norm(view.xy[span,runner]-view.xy[span,22])<1.6).any():
                return False
    return True


def _intervals(view,stamps,j,k):
    trace=view.trace
    if trace is None:
        return False
    for foot in (trace.owner,trace.measured):
        if foot is None:
            continue
        seen=foot[stamps]
        if ((seen>=0)&(seen!=j)&(seen!=k)).any():
            return False
        if j!=k and ((seen[5:]==j).any() or (seen[:-5]==k).any()):
            return False
    return trace.contested is None or not trace.contested[stamps].any()


def prove(view,a,b,j,k):
    """Return original camera indices for a confirmed link or abstain."""
    from .possession import CONTEST, FLIGHT
    opt=view.optical
    if (opt is None or not (0<=j<22 and 0<=k<22)
            or not 1<b-a<=(9 if j==k else 21) or not view.continuous(a,b)
            or view.no_ground[a:b+1].any() or view.path.barrier[a:b+1].any()
            or view.owner[a]!=j or view.owner[b]!=k
            or not view.direct[a,j] or not view.direct[b,k]
            or not view.direct[a,22] or not view.direct[b,22]
            or not view.known[a:b+1,22].all() or not opt.radar_ok[a:b+1].all()
            or view.intervening(a,b,j,k)):
        return
    states=view.path.states[a+1:b]
    if np.any((states==CONTEST)|(states==FLIGHT)|((states<22)&(states!=j)&(states!=k))):
        return
    ticks=np.arange(a,b+1)
    hidden=~view.direct[ticks,22]
    if not hidden.any():
        return
    if j==k:
        if (not view.identity.follows(a,b,j) or not view.direct[ticks,j].all()
                or (a,j) in view.edges.releases or (b,k) in view.edges.arrivals
                or (a,j) in view.launches):
            return
    elif (not view.identity.follows(a,b,j) or not view.identity.follows(a,b,k)
          or not view.known[ticks][:,[j,k]].all() or b-a<3):
        return
    ball=view.xy[ticks,22]
    if not np.isfinite(ball).all() or not _isolated(view,ticks,ball,j,k):
        return
    stamps=np.arange(a*5+2,b*5+3)
    if opt.group[stamps[0]]!=opt.group[stamps[-1]] or not _intervals(view,stamps,j,k):
        return
    times=opt.times[stamps]
    core=view.seconds[ticks]
    if (not np.isfinite(times).all() or not np.isfinite(core).all()
            or np.any(np.abs(times[::5]-core)>.012)
            or np.any(np.diff(times)<=.012) or np.any(np.diff(times)>.06)):
        return
    target=np.column_stack([np.interp(times,core,axis) for axis in ball.T])
    good,points,ray=touch_evidence._rays(opt,stamps,target,1.10)
    # A missing camera exposure can be bracketed. A measured competing
    # peak cannot be suppressed by choosing the one closer to the guide.
    rays=opt.floor[stamps]
    relevant=(opt.quality[stamps]>=.58)&(_norm(rays-target[:,None])<=1.65)
    if (relevant&(_norm(rays-points[:,None])>.60)).any():
        return
    take=np.flatnonzero(good)
    # A missing core must be seen itself, or separately bracketed within
    # a tenth of a second per side. No high-rate votes from a filled gap.
    if len(take)<max(7,len(times)*.50) or take[0]>1 or take[-1]<len(times)-2:
        return
    measured=times[take]
    missed=core[hidden]
    right=np.searchsorted(measured,missed)
    if ((right==0).any() or (right==len(measured)).any()
            or (measured[right]-missed>.105).any() or (missed-measured[right-1]>.105).any()
            or (np.diff(measured)>.204).any()):
        return
    path=points[take]
    dt=np.diff(measured)
    src=view.obs if view.obs is not None else getattr(view.trace,"peaks",None)
    if src is None or not goal_motion._registered(src,opt,stamps):
        return
    if j==k:
        boot=np.column_stack([np.interp(measured,core,axis) for axis in view.xy[ticks,j].T])
        offset=path-boot
        if ((_norm(offset)>2.35).any() or (_norm(np.diff(offset,axis=0))>8.*dt+.48).any()
                or (_norm(np.diff(path,axis=0))>12.*dt+.42).any()):
            return
    else:
        # A compact forward ground path without another collector. Direction
        # refers only to the initial measured route, independent of club.
        lane=path[-1]-path[0]
        length=float(_norm(lane))
        if length<3. or not 4.5<=length/(measured[-1]-measured[0])<=31.:
            return
        along=np.diff(path,axis=0)@lane/length
        off=np.abs((path[:,0]-path[0,0])*lane[1]-(path[:,1]-path[0,1])*lane[0])/length
        if ((along<-.35).any() or (along>35.*dt+.35).any()
                or (off>min(1.35,.45+.055*length)).any()):
            return
    return dict(clock="source_grid",start=int(a),end=int(b),hidden=hidden.nonzero()[0].tolist(),
                references=list(zip(map(int,stamps[take]),map(int,ray[take]),strict=True)))
