"""Merge compatible evidence without letting an alternate solve displace accepted rows."""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from .smoother import commit, runs
from .timeline import REFERENCE, ESTIMATE


def compatible(primary, alternate):
    if (primary.meta["match_id"] != alternate.meta["match_id"] or
            not primary.meta.get("vod") == alternate.meta.get("vod") or
            not primary.meta.get("start_us") == alternate.meta.get("start_us") or
            not np.array_equal(primary.live,alternate.live)):
        raise ValueError("Different source, start time, or active-play mask")
    if len(primary.time)!=len(alternate.time):
        raise ValueError("Different sample count")
    dt = primary.time-alternate.time
    if np.max(abs(dt))>.09 or np.ptp(dt)>.05:
        raise ValueError("View alignment needs explicit clock synchronization")


def residuals(track, secondary):
    """Match two anonymous sets afresh at a tick. Never assume equal slot numbering."""
    supported, seen = track.supported, secondary.supported
    direct = secondary.direct
    values = np.full_like(track.xy,np.nan)
    slots = np.full_like(track.source,-1,dtype=np.int16)
    quality = np.zeros_like(track.source)
    # A track from the other solve is evidence only when the rest of the team
    # agrees geometrically. Use at most one candidate for each open position.
    for t in np.flatnonzero(track.live & ~supported[:,:22].all(1)):
        for side in (0,1):
            ids = np.arange(11*side,11*(side+1))
            empty = ids[~supported[t,ids]]
            if not len(empty) or len(empty)>3:
                continue
            fixed = ids[supported[t,ids]]
            rows = ids[seen[t,ids]]
            if len(rows)<8:
                continue
            d = cdist(track.xy[t,fixed],secondary.xy[t,rows])
            a,b = linear_sum_assignment(np.minimum(d,2.51))
            close = d[a,b]<2.5
            if np.sum(close)<max(6,len(fixed)-3):
                continue
            free = np.ones(len(rows),bool)
            free[b[close]] = False
            free &= d.min(0)>1.65
            free &= direct[t,rows] | ((secondary.sigma[t,rows]>0)&(secondary.sigma[t,rows]<=13))
            if not free.any():
                continue
            extras = rows[free]
            if len(extras)>len(empty):
                continue
            if len(empty)==1:
                assignment = [(int(empty[0]),int(extras[0]))]
            else:
                # The reference is used only to order anonymous alternatives.
                # It is never accepted as a measured position.
                if not np.isfinite(track.xy[t,empty]).all():
                    continue
                cost = cdist(track.xy[t,empty],secondary.xy[t,extras])
                i,k = linear_sum_assignment(cost)
                assignment = [(int(empty[l]),int(extras[m])) for l,m in zip(i,k,strict=True)
                              if cost[l,m]<6 and np.sum(cost[:,m]<cost[l,m]+2)==1]
            for u,v in assignment:
                values[t,u] = secondary.xy[t,v]
                slots[t,u] = v
                quality[t,u] = 2 if direct[t,v] else 1
    return values,slots,quality


def _sequences(supported, mask, cuts, available):
    for start,end in runs(mask&~supported):
        rows = np.flatnonzero(available[start:end])+start
        if not len(rows):
            continue
        for tt in np.split(rows,np.flatnonzero(np.diff(rows)>3)+1):
            borders = np.flatnonzero(cuts[tt[0]+1:tt[-1]+1])+tt[0]+1
            for part in np.split(tt,np.searchsorted(tt,borders)):
                if len(part):
                    yield part


def merge(primary, alternative):
    compatible(primary,alternative)
    v,k,q = residuals(primary,alternative)
    support = primary.supported
    direct = alternative.direct
    alt = alternative.supported
    bounds = primary.boundaries | alternative.boundaries
    for j in range(23):
        if j==22:
            v[:,j] = alternative.xy[:,j]
            q[:,j] = np.where(direct[:,j],2,alt[:,j].astype(np.uint8))
            k[:,j] = 22
        for part in _sequences(support[:,j],primary.live,bounds,q[:,j]>0):
            if len(part)<2:
                continue
            a,b = int(part[0]),int(part[-1]+1)
            chain = v[part,j]
            # Require physical continuity of the extra observations and actual
            # measurements in the interval, never projections from both passes.
            strong = np.count_nonzero(q[part,j]>=2)
            if strong<max(2,len(part)*.32):
                continue
            if j!=22:
                if len(part)<3 or len(part)<(b-a)*.64:
                    continue
                if np.any(np.linalg.norm(np.diff(chain,axis=0),axis=-1) >
                          2.4*np.diff(part)+.25):
                    continue
                if len(np.unique(k[part,j]))>max(1,len(part)//5):
                    continue
            else:
                if len(part)<4 or strong<3:
                    continue
                # A continuous path must join at least one independently
                # supported neighbour or agree with a tracked HUD flight.
                connects = ((a>0 and support[a-1,j] and not bounds[a]) or
                            (b<len(support) and support[b,j] and not bounds[b]))
                if not connects and np.count_nonzero(alternative.source[part,j]==1)<2:
                    continue
            path = np.column_stack([np.interp(np.arange(a,b),part,chain[:,d]) for d in (0,1)])
            if commit(primary,j,a,b,path,np.full(len(path),1.5),a,b-1,6):
                if j!=22:
                    # No identity transfer from residual geometry alone.
                    primary.disputes[a:b] |= np.uint32(1<<j)
    return primary
