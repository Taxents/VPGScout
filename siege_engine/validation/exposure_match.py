"""Cross-check a new label against the legacy measured body at the same instant.

Legacy motion is on a nominal grid. Even a perfect presentation timestamp
cannot prove the phase of a separately decoded capture. Only the original
source exposure can contribute. Neighbouring exposures are negative controls.
There is no search for a different frame, player, account or fixture.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Frame:
    fresh: np.ndarray
    original: np.ndarray
    matched: np.ndarray
    support: np.ndarray


def _distance(left, right):
    delta = left[:,None,:2]-right[None,:,:2]
    return np.hypot(delta[:,:,0],delta[:,:,1])


def _eligible(bodies):
    return (bodies[:,3]>=.52)&(bodies[:,2]>=14)


def _cost(fresh, original):
    d = _distance(fresh,original)
    d[:,~_eligible(original)] = np.inf
    return d


def phase(fresh, before, original, after):
    """Match distinct feet without using a label, shirt, assigned slot or outcome.

    At least three *other* unambiguous moving bodies must prefer the proposed
    source exposure to both of its 15 Hz neighbours. A stationary scene alone
    cannot establish that the captures have the same phase.
    """
    if any(len(x)<2 or np.count_nonzero(_eligible(x))<4 for x in (fresh,before,original,after)):
        return None
    d = _cost(fresh,original)
    winner = d.argmin(1)
    first,second = np.partition(d,1,axis=1)[:,:2].T
    # Reciprocal uniqueness is important when a pile-up gave two head
    # localisations for one pair of boots, or a duplicate body was split.
    d[fresh[:,3]<.39] = np.inf
    back = d.argmin(0)[winner]
    rival = np.partition(d,1,axis=0)[1,winner]
    match = original[winner]
    visible = (fresh[:,3]>=.74)&(fresh[:,2]>=18)
    same = (_eligible(fresh)&(first<=1.5)&(second>=first+6.)&(rival>=first+6.)
            &(back==np.arange(len(fresh)))&(abs(match[:,2]-fresh[:,2])<=2.5)
            &(np.linalg.norm(match[:,4:7]-fresh[:,4:7],axis=1)<=45.))
    left = _cost(fresh,before).min(1)
    right = _cost(fresh,after).min(1)
    fixed = visible&same&(first+.5<left)&(first+.5<right)
    competing = visible&((left+.5<first)|(right+.5<first))
    votes = int(fixed.sum())
    if (votes<3 or votes<=int(competing.sum())+1 or votes<.4*np.count_nonzero(visible)):
        return None
    # The named body cannot supply any of its own three timing witnesses.
    support = votes-fixed.astype(int)
    use = same&(support>=3)&(first<=left+.25)&(first<=right+.25)
    return Frame(fresh,original,np.where(use,winner,-1),support)


def aligned(capture, bank, tick):
    """Use only the original even centre instant with a real foot on both readers."""
    o = capture.observations
    if (tick%2 or not 1<=tick<len(o.live)-1 or not o.live[tick] or o.cut[tick]
            or o.cut[tick+1] or not o.live[tick-1] or not o.live[tick+1]):
        return None
    i = 5*tick+2
    pts = o.pts[i]
    if pts==np.iinfo(np.int64).min:
        return None
    # The archive's even source indices are true 15 Hz feet. The legacy
    # odd-tick convenience fallback to the preceding foot is never used.
    if (i%2 or i+2>=len(bank.timestamps) or not np.isfinite(bank.timestamps[[i-2,i,i+2]]).all()
            or bank.timestamps[i]!=tick/6.):
        return None
    num,den = o.meta["timebase"]
    rate,unit = capture.receipt["rate"]
    seconds = (int(pts)-o.meta["origin_pts"])*num/den
    if abs(seconds-i/30.)>min(1/60.,.5*unit/rate)+.001:
        return None
    j = i//2
    return phase(o.bodies[tick],bank.bodies[j-1],bank.bodies[j],bank.bodies[j+1])


def _head(rows, point):
    dx = abs(rows[:,0]-point[0])
    dy = rows[:,1]-rows[:,2]-point[1]
    d = np.hypot(dx*1.35,np.minimum(abs(dy-19),abs(dy-35)))
    d[(rows[:,3]<.39)|(dx>13)|(dy<6)|(dy>44)] = np.inf
    i,k = d.argsort()[:2]
    if d[i]<=13 and d[k]>=d[i]+3. and rows[i,3]>=.64:
        return int(i)


def _foot(positions, foot):
    d = np.linalg.norm(positions-foot[:2],axis=1)
    i,k = d.argsort()[:2]
    if d[i]<=3. and d[k]>=d[i]+8.:
        return int(i)


def localize(frame, positions, height, point):
    """Return one legacy slot. All 22 positions compete before checking its side."""
    if (frame is None or positions.shape!=(22,2) or height.shape!=(22,)
            or not np.isfinite(positions).all() or not np.isfinite(height).all()):
        return None
    current = _head(frame.fresh,point)
    archived = _head(frame.original,point)
    if current is None or archived is None or frame.matched[current]!=archived:
        return None
    slot = _foot(positions,frame.fresh[current])
    if slot is None or _foot(positions,frame.original[archived])!=slot:
        return None
    error = positions-point
    d = np.hypot(error[:,0]*1.35,error[:,1]-19-1.8*height)
    a,b = d.argsort()[:2]
    if slot!=a or d[a]>10 or d[b]<d[a]+11:
        return None
    return slot,current,archived,int(frame.support[current])
