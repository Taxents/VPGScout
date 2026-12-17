"""Positive evidence at the end of a control or the start of a new one.

Release intent always comes from the first movement of the ball. A later
opposing holder cannot decide whether the two boots were contesting a
dribble or a pass was attempted. Boundary crossings require observations on
both sides of a painted line and are never attributed to the next receiver.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def separates(view,t,k,j):
    """Reject motion still explained by a dribble and a close foot challenge."""
    if k<=t or not view.continuous(t,k):
        return False
    if (p:=view.impulses.get(t)) and p.slot==j and p.kind in ("turn","release"):
        return True
    if not view.identity.follows(t,k,j) or not view.direct[k,j]:
        return True
    xy=view.xy
    before=xy[t,22]-xy[t,j]
    after=xy[k,22]-xy[k,j]
    relative=float(np.hypot(*(after-before)))
    span=view.seconds[k]-view.seconds[t]
    if np.hypot(*after)<1.9 and relative<1.6:
        return False
    # In a short tackle the ball can cross from one boot to another in
    # a single sample. Test pressure at departure, not the eventual winner.
    if relative<=2.45 and 0<span<=.385:
        opponents=np.arange((1-j//11)*11,(2-j//11)*11)
        pressure=opponents[view.physical[t,opponents]]
        d=xy[t,pressure]-xy[t,22]
        if (len(d) and (d[:,0]**2+d[:,1]**2).min()<2.45**2 and
                np.hypot(*(xy[k,22]-xy[t,22]))<2.6):
            return False
    return True


@dataclass(frozen=True,slots=True)
class Exit:
    last: int
    confirmed: int
    boundary: str
    xy: tuple[float,float]


def crossing(view,t,end,j):
    """Find a visible departure before a restart. No forecast across a cut.

    A single outlying point or a trajectory beginning outside the pitch
    cannot establish an exit. Require a second distinct observation beyond
    the line, sustained outward movement and no other contact. Leave the
    goal mouth and its immediate surroundings to the shot reader.
    """
    if end<t+3 or not view.continuous(t,end):
        return
    xy=view.xy[t:end+1,22]
    if not (0.<xy[0,0]<105. and 0.<xy[0,1]<68.):
        return
    usable=view.direct[t:end+1,22]
    bounds=np.column_stack((xy[:,0],105.-xy[:,0],xy[:,1],68.-xy[:,1]))
    beyond=np.any((bounds<-.35)&usable[:,None],axis=1)
    if not np.any(beyond[1:]&beyond[:-1]):
        return
    offset=int(np.flatnonzero(beyond[1:]&beyond[:-1])[0])
    if offset<2:
        return
    i=t+offset
    measured=usable[:offset+2]
    if (not measured[-4:].all() or measured.mean()<.70 or not view.known[t:i+2,22].all()
            or np.any(~measured[:-1]&~measured[1:]) or view.intervening(t,i+1,j)):
        return
    rivals=view.path.states[t+1:i+2]
    if np.any((rivals<22)&(rivals!=j)):
        return
    boundary=int(bounds[offset].argmin())
    a,b,c,d=bounds[offset-2:offset+2,boundary]
    if not (b>=0 and a>b+.22 and b>c+.3 and d<=c+.12 and min(c,d)<-.64):
        return
    # Do not reward a late, spurious peak switching between boundaries.
    if np.any(bounds[offset-2:offset+2].argmin(1)!=boundary):
        return
    q=xy[offset-1]+(xy[offset]-xy[offset-1])*(b/(b-c))
    if boundary<2 and abs(q[1]-34.)<=6.5:
        return
    if not (0<=q[0]<=105 and 0<=q[1]<=68):
        return
    # A deflection or a player at the exit invalidates responsibility
    # even when the previous touch was a plausible passing action.
    players=np.arange(22)
    players=players[players!=j]
    local=view.xy[i-1:i+2,players]-view.xy[i-1:i+2,22:23]
    near=np.sum(local*local,axis=2)<1.85**2
    physical=view.physical[i-1:i+2,players]
    if (near&physical).any():
        return
    if np.any(physical.sum(1)<18):
        return
    route=q-xy[0]
    travel=float(np.hypot(*route))
    if travel<3.:
        return
    projection=(xy[:offset+1]-xy[0])@(route/travel)
    if (np.diff(projection[usable[:offset+1]])<-.48).any():
        return
    return Exit(i,i+1,("left","right","top","bottom")[boundary],tuple(map(float,q)))
