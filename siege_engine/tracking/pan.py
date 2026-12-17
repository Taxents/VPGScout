"""Rectify panning views for a single camera and player registration.

All measurements stay in the original coordinates. The registration solver
temporarily receives the equivalent untilted rays, including static motion.
The final optical bearing then travels with each measured pose.
"""
from __future__ import annotations

from copy import copy
from dataclasses import dataclass

import numpy as np

from .ball import ground
from .geometry import IMAGE
from .registration import brackets, system
from .survey import Survey, identify
from .timeline import ORIGIN, SCALE


def rectify(pixel, model, theta):
    """Change bearing on the projected ground plane, preserving perspective.

    For a sensor ray p/(1 + lens*p.y), rotating the numerator gives (u,v).
    The equivalent untilted pixel is (u,v)/(1 + lens*(p.y-v)), so casting it
    through the regular perspective model recovers the rotated world ray.
    """
    dx, dy = (pixel-IMAGE).transpose(2, 0, 1)
    q = model[:, 1:2]*SCALE[0]/SCALE[1]
    lens = model[:, 0:1]*model[:, 2:3]
    s, c = np.sin(theta)[:, None], np.cos(theta)[:, None]
    u = c*dx-s*dy/q
    v = c*dy+s*dx*q
    return np.stack((u, v), axis=2)/(1.+lens*(dy-v))[:, :, None]+IMAGE


def _inliers(obs, pose, hits, active, theta):
    """Estimate the bearing from centred, uncontested camera/HUD inliers."""
    n = len(pose)
    vote = np.zeros(n)
    confidence = np.zeros(n)
    centroid = np.zeros((n, 2))
    t = np.flatnonzero(active & (hits >= 4) & np.isfinite(pose[:, 0]))
    for lo in range(0, len(t), 256):
        i = t[lo:lo+256]
        u = obs.bodies[i]
        h = obs.radar[i]
        uv = ground(u[:, :, :2], pose[i, None])-pose[i, None, :2]
        dot = (h[:, :, :2]-ORIGIN)*SCALE
        score = h[:, :, 2:4].max(2)
        good = ((u[:, :, 3] > .49) & (u[:, :, 1] > 55) &
                (u[:, :, 0] > 26) & (u[:, :, 0] < 934))
        c, s = np.cos(theta[i, None]), np.sin(theta[i, None])
        x = c*uv[:, :, 0]-s*uv[:, :, 1]+pose[i, 0:1]
        y = c*uv[:, :, 1]+s*uv[:, :, 0]+pose[i, 1:2]
        dist = ((x[:, :, None]-dot[:, None, :, 0])**2 +
                (y[:, :, None]-dot[:, None, :, 1])**2)
        close = (dist < 2.1**2) & good[:, :, None] & (score[:, None] > 160)
        clear = close & (close.sum(1) == 1)[:, None] & (close.sum(2) == 1)[:, :, None]
        j = clear.argmax(2)
        rc = np.arange(len(i))[:, None]
        d = dist[rc, np.arange(u.shape[1])[None], j]
        foot = dot[rc, j]
        w = (u[:, :, 3]*score[rc, j]/255.*clear.any(2))/(1.+d/3.5)
        bound = np.maximum(.05, w.sum(1))
        ma = (w[:, :, None]*uv).sum(1)/bound[:, None]
        mb = (w[:, :, None]*foot).sum(1)/bound[:, None]
        a, b = uv-ma[:, None], foot-mb[:, None]
        # Orthogonal Procrustes in two dimensions. Short baselines and an
        # implausible change from the verticals carry no angular evidence.
        cross = (w*(a[:, :, 0]*b[:, :, 1]-a[:, :, 1]*b[:, :, 0])).sum(1)
        inner = (w[:, :, None]*a*b).sum((1, 2))
        strength = (w[:, :, None]*a**2).sum((1, 2))
        heading = np.arctan2(cross, inner)
        count = clear.sum((1, 2))
        ok = ((count >= 5) & (strength >= 155.) & (abs(heading) < .14) &
              (abs(heading-theta[i]) < .075))
        weight = np.minimum(1.35, strength/520.)*np.minimum(1., (count-3)/5.)
        vote[i] = heading
        confidence[i] = np.where(ok, weight, 0.)
        centroid[i] = np.where((count >= 4)[:, None], ma, 0.)
    return vote, confidence, centroid


@dataclass
class Bearing:
    survey: Survey
    angle: np.ndarray
    nearby: np.ndarray
    marked: np.ndarray

    def warp(self, obs, model, live):
        """Construct only the arrays that registration reads in sensor pixels."""
        current = copy(obs)
        at = np.flatnonzero(self.survey.active & live)
        current.bodies = obs.bodies.copy()
        local = model[at]
        theta = self.angle[at]
        transformed = rectify(obs.bodies[at, :, :2], local, theta)
        current.bodies[at, :, :2] = np.where(obs.bodies[at, :, 3:4] > 0, transformed, 0.)
        current.lines = obs.lines.copy()
        samples = obs.lines[at].reshape(-1, 48, 2)
        raw = rectify(samples, local, theta).reshape(-1, 24, 4)
        present = (obs.lines[at] != 0).any(2, keepdims=True)
        current.lines[at] = np.where(present, np.rint(raw), 0).astype(np.int16)
        if getattr(obs, 'motion', None) is not None:
            current.motion = obs.motion.copy()
            delta = obs.motion[at, None, :2]+IMAGE
            current.motion[at, :2] = rectify(delta, local, theta)[:, 0]-IMAGE
        return current

    def refine(self, obs, pose, hits, live, cut):
        """Fuse directions within a shot without re-running camera registration."""
        valid = self.survey.active & live
        vote, confidence, centroid = _inliers(obs, pose, hits, valid, self.angle)
        axis = np.where(self.survey.measured, 5.,
                        np.where(self.marked, 1.3, np.where(self.nearby, .35, 0.)))
        mass = np.where(valid, axis+confidence, 0.)
        target = (axis*self.angle+confidence*vote)/np.maximum(.05, mass)
        continuous = valid & ~cut & np.r_[False, valid[:-1]]
        solved = system(target[:, None], mass, np.zeros((len(live), 1)),
                        .84*continuous, continuous, .58)[:, 0]
        anchored = ((confidence > .18) | self.marked) & valid
        a, b, left, right = brackets(anchored, ~continuous)
        t = np.arange(len(live))
        self.nearby = valid & ((left & (t-a <= 12)) | (right & (b-t <= 12)))
        new = np.where(self.nearby, solved, 0.)
        # Rotate about the measured inliers' centroid rather than shifting
        # the origin when only one side of the screen contains players.
        shift = np.exp(1j*self.angle)-np.exp(1j*new)
        offset = shift*(centroid[:, 0]+1j*centroid[:, 1])
        affected = self.nearby & (hits >= 4) & (abs(offset) < 1.70)
        pose[affected, 0] += offset.real[affected]
        pose[affected, 1] += offset.imag[affected]
        self.angle = new

    def landmarks(self):
        """Field estimates must still pass the independent motion-chain gate."""
        field = self.survey
        box, model = field.boxes, field.intrinsics
        measured = (field.measured & field.active & (abs(box[:, 2]-model[:, 2]) < .006) &
                    (abs(box[:, 5]-model[:, 1]) < .035) &
                    (abs(box[:, 6]-self.angle) < .014) &
                    (abs(box[:, 4]-model[:, 0]*box[:, 2]) < .00014))
        return np.where(measured[:, None], box[:, :6], np.nan)

    def store(self, track):
        active = self.nearby & np.isfinite(track.camera[:, 0])
        value = np.where(active, self.angle, 0.).astype(np.float32)
        track.yaw = value if value.any() else None


def prepare(lines, live, cut, model):
    """Identify a camera family locally, then infer a shot-bounded direction."""
    field = identify(lines, live)
    if field is None:
        return
    active = field.active
    model[active] = field.intrinsics[active]
    k, r, s = field.intrinsics.T
    q = r*SCALE[0]/SCALE[1]
    n = len(active)
    t = np.arange(n)
    v = field.vertical & active[:, None] & (field.length > 114.)
    j = (v*field.length).argmax(1)
    theta = np.arctan(q*(field.slope[t, j]-k*s*field.intercept[t, j]))
    exact = np.arctan(q*field.pair[:, 1])
    use = (np.isfinite(exact) & (abs(exact-theta) < .033) &
           (abs(field.pair[:, 0]-k*s) < .00025))
    theta[use] = exact[use]
    keep = (abs(theta) < .138) & live & active & v.any(1)
    trusted = active & field.measured
    keep |= trusted
    theta[trusted] = field.boxes[trusted, 6]
    theta[~keep] = 0.
    # Reject an isolated false line before fitting the angular trajectory.
    begin = cut.copy()
    begin[1:] |= active[1:] != active[:-1]
    a, b, left, right = brackets(keep, begin)
    lo, hi = np.maximum(t-1, 0), np.minimum(t+1, n-1)
    i, j = a[lo], b[hi]
    near = left[lo] & right[hi] & (t > i) & (t < j) & (j-i <= 24) & ~begin & ~begin[hi]
    expected = theta[i]+(theta[j]-theta[i])*(t-i)/np.maximum(j-i, 1)
    keep &= ~(near & ~trusted & (abs(theta-expected) > .028+.002*np.minimum(t-i, j-t)))
    a, b, left, right = brackets(keep, begin)
    good = (active & live & left & right & (b-a <= 24) &
            (abs(theta[a]-theta[b]) < .025+.015*(b-a)))
    alpha = (t-a)/np.maximum(b-a, 1)
    estimate = np.where(good, (1.-alpha)*theta[a]+alpha*theta[b], 0.)
    la = left & ~good & (t-a <= 10)
    rb = right & ~good & (b-t <= 10)
    estimate[la] = theta[a[la]]
    estimate[rb] = theta[b[rb]]
    supported = active & live & (good | la | rb)
    estimate[~supported] = 0.
    return Bearing(field, estimate, supported, keep)
