"""Local ranking of anonymous ball hypotheses. No gameplay or account labels.

Training and inference use the same camera, radar, and short-window features.
Portable shallow trees are numeric arrays. They never execute serialized code.
"""
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from .ball import N_IMAGE, N_RADAR

MODEL = Path(__file__).with_name("models") / "ball-association-v2.json"
FEATURE_VERSION = "paired-rays-v2"
FEATURE_COUNT = 46
LAGS = (1, 3)


def _distance(a):
    return np.sqrt(a[..., 0]*a[..., 0]+a[..., 1]*a[..., 1])


def features(obs, track, candidates):
    c = candidates
    n, k = c.quality.shape
    visible = np.nonzero((c.quality > .08) & track.live[:, None])
    t, j = visible
    if not len(t):
        return visible, np.empty((0, 0), np.float32)
    row = np.arange(len(t))
    radar = j >= N_IMAGE
    image_slot = np.minimum(j, N_IMAGE - 1)
    radar_slot = np.maximum(0, j - N_IMAGE)
    view = c.xy[t, j]
    q = c.quality[t, j]
    raw = c.confidence[t, j]
    pixel = obs.ball[5*t+2, image_slot, :2].copy()
    pixel[radar] = 0
    body = obs.bodies[t, :, :4]
    leg = body[:, :, :2] - pixel[:, None]
    height = np.maximum(14, body[:, :, 2])
    rel = _distance(leg) / height
    rel[(body[:, :, 3] < .33) | radar[:, None]] = 10
    ix = np.argmin(rel, axis=1)
    dbody = rel[row, ix]
    position = leg[row, ix, 1] / height[row, ix]
    position[dbody >= 10] = 0
    native = c.native[t, image_slot].copy()
    native[radar] = 0
    methods = np.arange(k) >= N_IMAGE
    same = methods[None, :] == radar[:, None]
    competitive = c.quality[t].copy()
    competitive[row, j] = 0.
    rival = np.where(same, competitive, 0).max(1)
    other = np.where(same, 0, competitive)
    paired = _distance(c.xy[t] - view[:, None])
    disparity = np.minimum(40, np.where(other > .25, paired, 40).min(1))
    corroboration = (other * np.exp(-.5 * (paired / 1.65)**2)).max(1)
    # A distant camera ray can match the HUD in flight. Its ground
    # intersection should then compete less effectively as a flat point.
    useful = (c.height > 1.) & (c.height < 15.) & (c.error < 1.8)
    strength = np.where(useful, np.exp(-.5 * (c.error / .93)**2), 0.)
    on_ray = (strength * c.quality[:, N_IMAGE:, None]).max(1)
    on_radar = (strength * c.ray_q[:, None]).max(2)
    high = np.column_stack((on_ray, on_radar))[t, j]
    focus = _distance(view - track.camera[t, :2])
    feats = [
        q, raw, radar, np.abs(view[:, 0]-52.5), np.abs(view[:, 1]-34),
        np.where(radar, 0., np.abs(pixel[:, 0]-480.)), pixel[:, 1],
        np.where(radar, 0., c.frozen[t, image_slot]),
        np.where(radar, c.conflict[t, radar_slot], 0.), dbody, position,
        native.mean(1), native.min(1), native.max(1), (native > .46).sum(1),
        rival, q - rival, (other > .65).sum(1), other.max(1),
        disparity, corroboration, high, focus, track.camera[t, 3]
    ]
    # Score the past and future independently. Absence, a new shot and
    # a phase change do not count as negative evidence about movement.
    for lag in LAGS:
        offsets = []
        supports = []
        for sign in (-1, 1):
            adj = np.clip(t + lag*sign, 0, n-1)
            valid = (adj == t + lag*sign) & (c.group[t] == c.group[adj])
            delta = c.xy[adj] - view[:, None]
            d = _distance(delta)
            weights = c.quality[adj] * np.exp(-.5 * (d / (2.5 * lag))**2)
            weights[~valid] = 0
            same_w = np.where(same, weights, 0.)
            cross_w = np.where(same, 0., weights)
            idx = weights.argmax(1)
            best = weights[row, idx]
            step = delta[row, idx].copy()
            step[best < .10] = 40
            offsets.append(step)
            supports.append(best)
            feats.extend((best, _distance(step), same_w.max(1), cross_w.max(1)))
        acceleration = _distance(offsets[0] + offsets[1])
        feats.extend((acceleration, np.minimum(*supports)))
        if lag == 1:
            # At speed the HUD can trail an exposure. Compare distance
            # along a measured direction within a fraction of a grid tick,
            # without moving the timestamp or fabricating a direct position.
            v = .5 * (offsets[1] - offsets[0])
            aligned = (acceleration < 2.8) & (np.minimum(*supports) > .12)
            v[~aligned] = 0
            residual = c.xy[t] - view[:, None]
            shift = (residual * v[:, None]).sum(2) / np.maximum(.25, (v*v).sum(1))[:, None]
            shifted = residual - v[:, None] * shift.clip(-.4, .4)[:, :, None]
            lag_match = (other * np.exp(-.5 * (_distance(shifted) / 1.35)**2)).max(1)
            feats.extend((lag_match, lag_match - corroboration))
    a = np.column_stack(feats)
    return visible, np.nan_to_num(a, nan=-1, posinf=100, neginf=-100).astype(np.float32)


@lru_cache(maxsize=1)
def read():
    d = json.loads(MODEL.read_bytes())
    if (d["format"] != 2 or d["objective"] != "local-2.5m"
            or d.get("features") != FEATURE_VERSION
            or d.get("layout") != [N_IMAGE, N_RADAR]):
        raise ValueError("Incompatible acquisition calibration")
    prior = float(d["baseline"])
    feature = np.array(d["feature"], np.int32)
    threshold = np.array(d["threshold"], np.float32)
    values = np.array(d["values"], np.float32)
    if (feature.ndim != 2 or not feature.size or threshold.shape != feature.shape
            or values.shape != (len(feature), feature.shape[1]+1)
            or (values.shape[1] & (values.shape[1]-1))
            or feature.min() < 0 or feature.max() >= FEATURE_COUNT
            or not np.isfinite(prior) or not np.isfinite(threshold).all()
            or not np.isfinite(values).all()):
        raise ValueError("Invalid acquisition calibration arrays")
    return prior, feature, threshold, values


def probability(x, model):
    # Rows and complete trees both occupy contiguous numeric arrays. Flatten
    # their addresses once per block so each depth needs only 1-D gathers.
    prior, feature, threshold, values = model
    if x.ndim != 2 or x.shape[1] != FEATURE_COUNT:
        raise ValueError("Incompatible acquisition feature vector")
    out = np.empty(len(x), np.float32)
    width = feature.shape[1]
    levels = int(np.log2(width+1))
    trees = np.arange(len(feature), dtype=np.int32)[None, :]
    base, leaves = trees*width, trees*(width+1)-width
    flat, limit, value = feature.ravel(), threshold.ravel(), values.ravel()
    for a in range(0, len(x), 2048):
        rows = x[a:a+2048]
        row = np.arange(len(rows), dtype=np.int32)[:, None]*FEATURE_COUNT
        samples = rows.ravel()
        offsets = np.ones((len(rows), len(feature)), np.int32)
        offsets += rows[:, feature[:, 0]] > threshold[:, 0]
        for _ in range(1, levels):
            index = base+offsets
            chosen = row + flat[index]
            offsets *= 2
            offsets += 1
            offsets += samples[chosen] > limit[index]
        pred = value[leaves+offsets].sum(1) + prior
        out[a:a+len(rows)] = 1/(1+np.exp(-np.clip(pred, -24, 24)))
    return out


def calibrated(obs, track, candidates):
    model = read()
    (t, j), x = features(obs, track, candidates)
    q = candidates.quality
    answer = np.zeros_like(q)
    if len(x):
        p = probability(x, model)
        # No raw-confidence floor. A competing remote peak can be bright
        # yet unsupported by any camera, nearby motion or neighbouring cue.
        answer[t, j] = .86 * p + .14 * q[t, j]
    return answer
