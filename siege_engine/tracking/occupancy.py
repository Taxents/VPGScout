"""Local sparse occupancy adjustment for disputed two-ended player estimates."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy.sparse import diags, vstack
from scipy.sparse.linalg import lsqr

from .smoother import _second_difference


@lru_cache(maxsize=16)
def projection(n):
    """Solve the fixed-endpoint LSQR system once per live gap length.

    For correction u and measured crowding residual d, minimise the sum of
    squared errors of u-d and 1.35 times the second differences of u. The
    original measured endpoints have correction exactly zero. The design is
    independent of matches, slots and data, so its linear map can be reused.
    """
    if not 9 <= n <= 23:
        raise ValueError("Invalid occupancy window")
    curvature = _second_difference(n+2)[:,1:-1]
    matrix = vstack((diags(np.ones(n),0),1.35*curvature),format='csr')
    unit = np.eye(2*n,n)
    weights = np.column_stack([
        lsqr(matrix,b,atol=1.e-9,btol=1.e-9,iter_lim=n*3)[0] for b in unit.T
    ])
    weights.flags.writeable = False
    return weights


def refine(track, reliable, slot, left, right, path, sigma):
    """Resolve avoidable overlaps against occupied, independently observed ground.

    Never displace the measured player, choose a side at an exact crossing,
    or use one reconstructed path to adjust another. All corrected points
    keep an uncertainty at least as large as before and remain anonymous.
    """
    n = right-left-1
    if n < 9 or n > 23:
        return path,sigma
    team = np.arange(slot//11*11,(slot//11+1)*11)
    team = team[team != slot]
    span = slice(left+1,right)
    ok = (reliable[span,team] & reliable[left:right-1,team] &
          reliable[left+2:right+1,team])
    delta = path[:,None,:]-track.xy[span,team]
    d2 = np.where(ok, np.sum(delta**2,axis=2), np.inf)
    nearest = np.argmin(d2,axis=1)
    ticks = np.arange(n)
    distance = np.sqrt(d2[ticks,nearest])
    clear = ((d2 < 1.75**2).sum(1)==1) & (distance < 1.25) & (distance > .15)
    if not clear.any():
        return path,sigma
    residual = np.zeros_like(path)
    residual[clear] = ((1.25/distance[clear]-1.)[:,None] *
                       delta[clear,nearest[clear]])
    correction = projection(n)@residual
    size = np.linalg.norm(correction,axis=1)
    gain = min(1.,.35/max(1.e-6,size.max()))
    updated = path+gain*correction
    chain = np.vstack((track.xy[left,slot],updated,track.xy[right,slot]))
    if (np.max(np.linalg.norm(np.diff(chain,axis=0),axis=1)) > 2.45
            or (updated<[-1.5,-1.5]).any() or (updated>[106.5,69.5]).any()
            or not np.isfinite(updated).all()):
        return path,sigma
    return updated, np.hypot(sigma,gain*size)
