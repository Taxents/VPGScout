"""Fixture-local side corroboration from isolated bodies and raw HUD positions.

Team votes are independent of any proposed account-to-tracklet assignment.
There is deliberately no return value that could name a player at an action.
"""
from collections import defaultdict
import cv2
import numpy as np

from siege_engine.tracking.ball import ground
from siege_engine.tracking.kits import palette
from siege_engine.tracking.registration import trusted_radar
from siege_engine.tracking.pitch import radar_xy


def _raw_side(track,obs,t,k,*,calibration):
    """A distinct radar peak must agree with the body's projected feet."""
    p=ground(obs.bodies[t,k,:2],track.pose(t))
    r=trusted_radar(track,obs.radar)[t]
    d=np.linalg.norm(radar_xy(track,r,ticks=t)-p[:,None],axis=-1)
    confidence=r[:,:,2:4]
    d[confidence.max(2)<(165 if calibration else 150)]=np.inf
    dist,runner=np.partition(d,1,axis=1)[:,:2].T
    q=confidence[np.arange(len(t)),d.argmin(1)]
    if calibration:
        ok=(dist<1.4)&(runner>=dist+2.5)&(q.max(1)>=190)&(q.min(1)<=65)
    else:
        ok=(dist<=1.65)&(runner>=dist+.95)&(q.max(1)>170)&(q.min(1)<85)
    return np.where(ok,q.argmax(1),-1)


def _colours(obs,t,k):
    bgr=obs.bodies[t,k,4:7].clip(0,255).astype(np.uint8)
    return cv2.cvtColor(bgr[:,None],cv2.COLOR_BGR2LAB).reshape(-1,3).astype(np.float32)


def _display(hit):
    return (hit.get("kind")=="display_name" and hit.get("neural") is True
            and not hit.get("conflict") and not hit.get("paired") and .94<=hit.get("q",0.)<=1.)


def _display_clubs(track,groups,matches,proof,against):
    """Allow a team-only vote supported by repeated text, isolated radar and kit.

    Even a complete display name is weaker than a registered handle. Require
    two separate short local repetitions at least thirty seconds apart, each
    on a distinct, continuously measured and unchallenged fragment. The
    orientation caller still requires five exposures in three time windows.
    No name or action is returned from this path.
    """
    sides=defaultdict(set)
    readers=defaultdict(set)
    readings=defaultdict(set)
    for cue,k,hit in matches:
        t,j,u=cue.tick,cue.slot,cue.uid
        f=int(groups[t,j])
        sides[u].add(j//11)
        readers[f].add(u)
        if (f>=0 and u not in against and not cue.direct and _display(hit)
                and u in proof and t in proof[u][j//11]):
            readings[u,j,f].add(t)
    direct=track.direct
    blocked=track.blocked
    runs=defaultdict(list)
    for (u,j,f),times in readings.items():
        if sides[u]!={j//11} or readers[f]!={u}:
            continue
        ticks=sorted(times)
        for a,b in zip(ticks,ticks[1:]):
            if (2<=b-a<=6 and direct[a:b+1,j].all() and not blocked[a:b+1].any()
                    and (groups[a:b+1,j]==f).all()):
                runs[u].append((a,b,f))
    for u,episodes in runs.items():
        if any(f!=g and b+180<=c for _,b,f in episodes for c,_,g in episodes):
            yield u,proof[u]


def shirt_sides(track,obs,matches,keepers,*,groups=None):
    """Withhold the entire half-minute around each label plus a ten-second margin."""
    if len(matches)<5:
        return {}
    eligible=~track.blocked&np.isfinite(track.camera).all(1)&(track.camera[:,3]<=1.1)
    probes=np.flatnonzero(eligible)[::max(5,len(eligible)//1200)]
    i,k=np.nonzero(obs.bodies[probes,:,3]>=.80)
    t=probes[i]
    if len(t)<120:
        return {}
    side=_raw_side(track,obs,t,k,calibration=True)
    keep=side>=0
    colours=_colours(obs,t[keep],k[keep]) if keep.any() else None
    if colours is None:
        return {}
    anchors,side=t[keep],side[keep]
    rows=[(cue,k,cue.direct or hit.get("votes",0)>=2) for cue,k,hit in matches
          if cue.uid not in keepers and eligible[cue.tick]
          and (cue.direct or hit.get("votes",0)>=2 or _display(hit))]
    if not rows:
        return {}
    t=np.array([cue.tick for cue,_,_ in rows])
    k=np.array([k for _,k,_ in rows])
    marks=_raw_side(track,obs,t,k,calibration=False)
    observed=_colours(obs,t,k)
    votes=defaultdict(lambda:[set(),set()])
    display=defaultdict(lambda:[set(),set()])
    against=set()
    for block in np.unique(t//180):
        test=(t//180==block)&(marks>=0)
        if not test.any():
            continue
        train=(anchors<block*180-60)|(anchors>=block*180+240)
        models=[palette(colours[train&(side==j)],60) for j in (0,1)]
        if not all(models):
            continue
        centres=np.stack([m[0] for m in models])
        separation=np.linalg.norm(centres[0]-centres[1])
        if separation<32.:
            continue
        for i in np.flatnonzero(test):
            cue,_,primary=rows[i]
            team=cue.slot//11
            if marks[i]!=team:
                against.add(cue.uid)
                continue
            d=np.linalg.norm(centres-observed[i],axis=1)
            if (d[team]<min(models[team][1],.65*separation)
                    and d[1-team]-d[team]>=max(18.,.25*separation)):
                target=votes if primary else display
                target[cue.uid][team].add(cue.tick)
            elif (d[1-team]<min(models[1-team][1],.65*separation)
                    and d[team]-d[1-team]>=max(18.,.25*separation)):
                against.add(cue.uid)
    if display:
        if groups is None:
            from .attribution import tracklets
            groups=tracklets(track)
        for uid,pair in _display_clubs(track,groups,matches,display,against):
            for team in (0,1):
                votes[uid][team].update(pair[team])
    return dict(votes)
