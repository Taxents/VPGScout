"""Fixture-scoped outfield and goalkeeper appearance from measured correspondences.

A screen pointer colour is useful anonymous team evidence. Its mapping is
learned from actual register/kit agreement and never implies an account.
"""
from __future__ import annotations

import cv2
import numpy as np
from .timeline import ORIGIN,SCALE


class Appearance:
    """Keep local shirt decisions for bodies that lack an initial projection.

    The primary solve fits each window once. For an unregistered image the
    goalkeeper's box cannot be checked yet, so store its side and defended
    end as four independent candidate bits. Nothing here identifies a user.
    """

    def __init__(self, obs):
        shape = obs.bodies.shape[:2]
        self.side = np.full(shape, -1, np.int8)
        self.boxes = np.zeros(shape, np.uint8)
        self.outfield = None
        self.certain = np.zeros(shape, bool)
        self.objections = None
        self.withheld = None

    def project(self, xy, ticks):
        result = self.side.copy()
        pos = xy[ticks]
        boxes = self.boxes[ticks]
        inside = abs(pos[:, :, 1]-34) < 21
        pending = result[ticks]
        for side in (0, 1):
            left = ((boxes & (1 << (side*2))) != 0) & (pos[:, :, 0] < 19)
            right = ((boxes & (2 << (side*2))) != 0) & (pos[:, :, 0] > 86)
            pending[inside & (left | right)] = side
        result[ticks] = pending
        return result


def correspondences(obs,xy,good,radar=None):
    """Mutual nearest foot and HUD pairs. Reject shared or crowded anchors."""
    n=len(xy)
    output=np.full(good.shape,-1,np.int8)
    for begin in range(0,n,160):
        span=slice(begin,begin+160)
        hud=(obs.radar if radar is None else radar)[span]
        p=((hud[:,:,:2].astype(np.float32)-ORIGIN)*SCALE).astype(np.float32)
        d=xy[span,:,None,0]-p[:,None,:,0]
        e=xy[span,:,None,1]-p[:,None,:,1]
        d=d*d+e*e
        d[~good[span]]=100.
        q=hud[:,:,2:4]
        high=q.max(2)>175
        d=np.where(high[:,None],d,100.)
        nearest=np.argmin(d,2)
        back=np.argmin(d,1)
        batch=np.arange(len(d))[:,None]
        body=np.arange(d.shape[1])[None]
        valid=(d[batch,body,nearest]<1.5**2)&(back[batch,nearest]==body)
        valid&=(obs.bodies[span,:,3]>.60)
        winner=q.argmax(2)[batch,nearest]
        output[span]=np.where(valid,winner,-1)
    return output


def classes(anchors,marker):
    """Learn which shirt side each pointer represents, independently.

    A single common colour, or a marker palette that repeats on different
    teams, does not identify a person. The two sides need not both display
    controllers in order to learn the visible one.
    """
    lookup=np.full(16,-1,np.int8)
    valid=(anchors>=0)&(marker>0)
    if not valid.any():
        return lookup
    counts=np.bincount(marker[valid].astype(int)*2+anchors[valid],minlength=32).reshape(-1,2)
    total=counts.sum(1)
    peak=counts.max(1)
    trusted=(total>=9)&(peak>=.86*total)
    lookup[trusted]=counts[trusted].argmax(1)
    common=counts[4:].sum(0)
    if common.sum()>=30 and common.max()>=.89*common.sum():
        weak=np.flatnonzero(total[4:]<9)+4
        lookup[weak]=common.argmax()
    return lookup


def palette(values, minimum):
    if len(values)<minimum:
        return None
    centre=np.median(values,axis=0)
    resid=np.linalg.norm(values-centre,axis=1)
    good=values[resid<max(20.,np.median(resid)*2.1)]
    if len(good)<minimum:
        return None
    centre=np.median(good,axis=0)
    spread=np.median(np.linalg.norm(good-centre,axis=1))
    return centre,max(26.,min(55.,2.8*spread+7.))


def classify(track,obs,xy,good,radar=None,*,with_strength=False,appearance=None):
    lab=cv2.cvtColor(np.clip(obs.bodies[:,:,4:7],0,255).astype(np.uint8),
                     cv2.COLOR_BGR2LAB).astype(np.float32)
    anchors=correspondences(obs,xy,good&(track.camera[:,3:4]<1.3),radar)
    marker=np.zeros(good.shape,np.int16)
    if obs.markers is not None:
        m=obs.markers
        reliable=(m[:,:,3]>=.67)&(m[:,:,2]>=1)&(m[:,:,2]<=14)
        marker[reliable]=m[:,:,2][reliable].astype(np.int16)
    side=np.full(good.shape,-1,np.int8)
    kit=side.copy()
    witness=np.zeros(good.shape,bool)
    strong=np.zeros(good.shape,bool)
    valid=track.live
    n=len(good)
    # A short local atlas bridges fades and kickoffs without carrying a
    # shirt assignment across a match or through a kit change.
    for a in range(0,n,150):
        b=min(n,a+150)
        if not valid[a:b].any():
            continue
        fit=slice(max(0,a-60),min(n,b+60))
        span=slice(a,b)
        target=anchors[fit]
        model=[palette(lab[fit][target==c],24) for c in (0,1)]
        labels=classes(target,marker[fit])
        observed=labels[marker[span]]
        pointers=observed>=0
        side[span]=observed
        witness[span]=pointers
        if appearance is not None:
            appearance.side[span]=observed
        if not all(model):
            continue
        centres=np.stack([m[0] for m in model])
        separation=np.linalg.norm(centres[0]-centres[1])
        if separation<24:
            continue
        dist=np.linalg.norm(lab[fit,:,None,:]-centres,axis=3)
        best=dist.min(2)
        which=dist.argmin(2)
        gates=np.array([m[1] for m in model])
        shirt=(best<gates[which])&(abs(dist[:,:,1]-dist[:,:,0])>min(24.,.39*separation))
        shirt&=(best<.74*separation)
        # A player triangle and a disc can be confused repeatedly even when
        # the shirts are well separated. Learn that controller's *team* again
        # from unambiguous colours. Never map a pointer to a roster account.
        distinct=(shirt & (best<.52*separation) & (best<.76*gates[which])
                  & (abs(dist[:,:,1]-dist[:,:,0])>max(23.,.40*separation))
                  & (obs.bodies[fit,:,3]>.65))
        certain=distinct & good[fit]
        shirt_labels=np.where(certain,which,-1)
        by_shirt=classes(shirt_labels,marker[fit])
        visible=marker[fit][certain]
        evidence=np.bincount(visible,minlength=16)
        independent=(evidence>=12)&(by_shirt>=0)
        labels[independent]=by_shirt[independent]
        observed=labels[marker[span]]
        pointers=observed>=0
        witness[span]=pointers
        j=slice(a-fit.start,b-fit.start)
        measured=np.where(shirt[j],which[j],-1)
        kit[span]=measured
        conflict=pointers&(measured>=0)&(observed!=measured)
        fused=np.where(pointers,observed,measured)
        fused[conflict]=-1
        witness[span]&=~conflict
        strong[span]=certain[j]&~conflict
        if appearance is not None:
            appearance.side[span]=np.where(pointers|distinct[j],fused,-1)
            # Retain exact colour agreement separately from body confidence.
            # A clipped shirt can expose a missing player but cannot give a foot.
            appearance.certain[span]=((best[j]<.48*separation)&(best[j]<.68*gates[which[j]])
                            &(abs(dist[j,:,1]-dist[j,:,0])>max(23.,.40*separation))
                            &(measured==which[j])&~conflict)
        # A distinct goalkeeper kit needs repeated measurements by that
        # goal, spread across several ticks. The referee, usually isolated
        # near midfield, contributes no shirt prototype to either side.
        pos=xy[fit]
        for c in (0,1):
            use=(target==c)&(abs(pos[:,:,1]-34)<18)&(best>36.)
            left=use&(pos[:,:,0]<16.5)
            right=use&(pos[:,:,0]>88.5)
            own=left if left.sum()>right.sum() else right
            if own.sum()<12 or own.sum()<.8*use.sum():
                continue
            goalkeeper=palette(lab[fit][own],10)
            if goalkeeper is None:
                continue
            colour,spread=goalkeeper
            if np.linalg.norm(centres-colour,axis=1).min()<39:
                continue
            box=(pos[j,:,0]<19 if own is left else pos[j,:,0]>86)&(abs(pos[j,:,1]-34)<21)
            difference=np.linalg.norm(lab[span]-colour,axis=2)
            keeper=(difference<min(spread,34.))&(difference+15.<best[j])
            keeper&=(observed<0)|(observed==c)
            if appearance is not None:
                appearance.boxes[span][keeper] |= 1 << (2*c+int(own is right))
            keeper&=box
            fused[keeper]=c
            kit[span][keeper]=2
        side[span]=fused
    if with_strength:
        # A marked out-of-bounds foot may be examined by the independent
        # restart check. It cannot itself train the in-field colour model.
        side[~good & ~witness]=-1
        if appearance is not None and obs.markers is not None:
            from .officials import measured as suspect_feet
            hud = obs.radar if radar is None else radar
            appearance.objections = suspect_feet(track,obs,xy,good,hud,side,kit,lab)
            appearance.outfield = kit
        return side,kit,witness,strong
    side[~good]=-1
    return side,kit,witness
