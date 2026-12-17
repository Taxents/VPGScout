"""Local constant-acceleration smoothing with fixed observation endpoints.

RTS coefficients depend only on the gap and available flanks. Computing them
once avoids a matrix inversion for each player and each frame. Direct samples
stay fixed. Unsupported samples may be displayed but cannot credit events.
"""
from functools import lru_cache

import numpy as np
from scipy.sparse import diags, vstack
from scipy.sparse.linalg import lsqr

from .timeline import BRIDGE, ESTIMATE, REFERENCE, LIVE, CUT, STOP, RESTART, PHASE


def runs(mask):
    change = np.diff(np.r_[False,mask,False].astype(np.int8))
    return zip(np.flatnonzero(change == 1),np.flatnonzero(change == -1),strict=True)


@lru_cache(maxsize=256)
def weights(count, left=2, right=2, ball=False, hz=6):
    """Scalar state, evaluated against basis measurements to yield a linear map."""
    if not (0 < count <= 96 and 0 <= left <= 2 and 0 <= right <= 2):
        raise ValueError("Invalid interpolation window")
    dt = 1/hz
    F = np.array([[1.,dt,.5*dt**2],[0.,1.,dt],[0.,0.,1.]])
    Q = np.array([[dt**5/20,dt**4/8,dt**3/6],
                  [dt**4/8,dt**3/3,dt**2/2],
                  [dt**3/6,dt**2/2,dt]]) * (115. if ball else 18.)
    observations = list(range(left+1)) + list(range(left+count+1,left+count+right+2))
    basis = np.eye(len(observations))
    z = dict(zip(observations,basis,strict=True))
    m = np.zeros((3,len(observations)))
    m[0] = basis[0]
    P = np.diag([.09,225 if ball else 36,64 if ball else 16])
    states, cov, prior, unc = [], [], [], []
    for t in range(observations[-1]+1):
        if t:
            m = F@m
            P = F@P@F.T+Q
        prior.append(m)
        unc.append(P)
        if t in z:
            variance = .00001 if t in (left,left+count+1) else .18
            K = P[:,0]/(P[0,0]+variance)
            m = m+np.outer(K,z[t]-m[0])
            P = P-np.outer(K,P[0])
        states.append(m)
        cov.append(P)
    for i in range(len(states)-2,-1,-1):
        J = np.linalg.solve(unc[i+1],F@cov[i]).T
        states[i] = states[i]+J@(states[i+1]-prior[i+1])
        cov[i] = cov[i]+J@(cov[i+1]-unc[i+1])@J.T
    gap = slice(left+1,left+count+1)
    return (np.stack(states)[gap,0],np.sqrt(np.maximum(0,np.stack(cov)[gap,0,0])))


def local_path(xy, a, b, i0, i1, *, ball=False):
    """Missing [a,b) within shot [i0,i1), with measured samples on both sides."""
    if not i0 < a < b < i1:
        raise ValueError("Cannot interpolate across a camera cut")
    l = min(2,a-i0-1)
    r = min(2,i1-b-1)
    M, sigma = weights(b-a,l,r,ball)
    z = np.vstack((xy[a-1-l:a],xy[b:b+1+r]))
    estimate = M@z
    straight = np.linspace(xy[a-1],xy[b],b-a+2)[1:-1]
    # Abrupt switches of velocity are common in Clubs. Keep the two-sided
    # estimate close to the feasible envelope for this specific interval.
    spread = np.linalg.norm(estimate-straight,axis=1)
    cap = min(2.4 if ball else 1.65, (b-a)*(.28 if ball else .15))
    estimate = straight + (estimate-straight)*np.minimum(1,cap/np.maximum(spread,.00001))[:,None]
    return estimate, np.hypot(sigma,.25) + .25*spread


@lru_cache(maxsize=64)
def _second_difference(n):
    return diags([1.,-2.,1.],[0,1,2],shape=(n-2,n),format="csr")


def refine(xy, certainty, smooth=2.25):
    """Tiny sparse fit for irregular measurements. Zero certainty means absent."""
    n = len(xy)
    if n < 3 or len(certainty) != n or np.count_nonzero(certainty) < 2:
        raise ValueError("Insufficient independent anchors")
    w = np.sqrt(np.clip(certainty,0,1e4))
    A = vstack((diags(w), _second_difference(n)*smooth),format="csr")
    b = np.vstack((np.nan_to_num(xy)*w[:,None],np.zeros((n-2,2))))
    return np.column_stack([lsqr(A,b[:,i],atol=1e-6,btol=1e-6,iter_lim=2*n)[0] for i in (0,1)])


def ball_boundaries(track):
    """Split at changes of play state and on *both* sides of an ambiguous ball."""
    cuts = track.boundaries.copy()
    phase = track.flags & (STOP | RESTART | PHASE)
    disputed = (track.disputes & (1 << 22)) != 0
    cuts[1:] |= (phase[1:] != phase[:-1]) | disputed[1:] | disputed[:-1]
    return cuts


def holes(track, j):
    """Find only gaps delimited by independent direct evidence in this shot."""
    direct = track.direct[:,j]
    cuts = ball_boundaries(track) if j == 22 else track.boundaries
    start = np.maximum.accumulate(np.where(cuts,np.arange(len(cuts)),0))
    next_cut = np.r_[np.flatnonzero(cuts),len(cuts)]
    rows = np.flatnonzero(direct)
    for a,b in runs(track.live & ~track.supported[:,j]):
        ii = np.searchsorted(rows,a)
        if ii == 0 or ii == len(rows):
            continue
        x,y = int(rows[ii-1]), int(rows[ii])
        if start[x] != start[y]:
            continue
        i0 = max(start[x],x-2)
        while i0 < x and not np.all(direct[i0:x]):
            i0 += 1
        i1 = min(next_cut[np.searchsorted(next_cut,y,side="right")],y+3)
        while i1>y+1 and not np.all(direct[y+1:i1]):
            i1 -= 1
        yield a,b,x,y,i0,i1


def commit(track, j, a, b, path, sigmas, left, right, method, *, code=ESTIMATE):
    """Never use a proposed bridge to reassign an already-supported actor."""
    if not (0 <= a < b <= len(track.pts)) or len(path) != b-a:
        raise ValueError("Bad reconstruction bounds")
    if np.any((track.source[a:b,j]>0)&(track.source[a:b,j]<REFERENCE)):
        raise ValueError("Would overwrite supported evidence")
    if not np.all(track.live[a:b]) or np.any(track.boundaries[a+1:b]):
        return False
    if not np.isfinite(path).all() or np.any(path<[-2.5,-2.5]) or np.any(path>[107.5,70.5]):
        return False
    start, end = a,b
    cap = 7.38 if j==22 else 2.98
    if a>0 and not track.boundaries[a] and 0 < track.source[a-1,j] < REFERENCE:
        start -= 1
    if b<len(track.pts) and not track.boundaries[b] and 0 < track.source[b,j] < REFERENCE:
        end += 1
    chain = np.vstack((track.xy[start:a,j],path,track.xy[b:end,j]))
    if np.any(np.linalg.norm(np.diff(chain,axis=0),axis=-1)>cap):
        return False
    if j!=22:
        team = np.arange((j//11)*11,(j//11+1)*11)
        team = team[team!=j]
        delta = np.linalg.norm(track.xy[a:b,team]-path[:,None],axis=-1)
        if np.any((delta<.9)&(track.source[a:b,team]>0)&(track.source[a:b,team]<REFERENCE)):
            return False
    track.xy[a:b,j] = path
    track.source[a:b,j] = code
    track.sigma[a:b,j] = np.clip(np.ceil(np.asarray(sigmas)*10),1,254)
    track.repairs.append([j,int(a),int(b),int(left),int(right),int(method)])
    return True


def bridge(track):
    """Fill short, plausible paths only. Screen measurements are handled separately."""
    direct = track.direct
    for j in range(23):
        ball = j == 22
        for a,b,x,y,lo,hi in list(holes(track,j)):
            span = y-x
            if span > (17 if ball else 29):
                continue
            if (not direct[x,j] or not direct[y,j] or
                    np.any(track.disputes[x:y+1] & (1<<j))):
                continue
            dist = np.linalg.norm(track.xy[x,j]-track.xy[y,j])
            if dist > (4.4 if ball else 1.53)*span:
                continue
            if ball and (span>9 and dist>3.0):
                continue
            path, sigma = local_path(track.xy[:,j],x+1,y,lo,hi,ball=ball)
            if np.max(sigma) > (2.4 if ball else 2.75):
                continue
            sl = slice(a-x-1,b-x-1)
            commit(track,j,a,b,path[sl],sigma[sl],x,y,1,code=BRIDGE)
    return track
