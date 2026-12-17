"""Clubs-specific out-of-fixture chance quality and signed possession value."""
from __future__ import annotations

import numpy as np
from .calibration import Calibration

from .events import FAILURE,SUCCESS,UNKNOWN


def valid(p):
    return p is not None and len(p)==2 and 0<=p[0]<=105 and 0<=p[1]<=68


def samples(events):
    """Outcomes belong to the team. No player name is a feature or a target."""
    shots = []
    actions = []
    for e in events:
        pos = e.data.get("origin")
        if not valid(pos) or e.outcome not in (SUCCESS,FAILURE):
            continue
        if e.kind=="shot":
            shots.append([*pos,int(e.outcome==SUCCESS)])
        if e.kind=="pass":
            # A lapse or cut ends a possession; no article of play beyond
            # that boundary may label a control as a chance.
            if "future_shot" in e.data:
                actions.append([*pos,int(e.data["future_shot"])])
    return dict(chances=shots,controls=actions)


def label_possessions(events,groups,track):
    """Shot within eight real seconds of a pass, or a witnessed turnover.

    Only a connected series of releases and receptions can establish a
    target. A later shot in the same camera view is insufficient. Neither
    an intervening unknown action nor the end of a recording counts as zero.
    """
    seconds=track.time
    watched=(track.supported[:,22]&~track.ball_disputed&~track.blocked)
    segments=np.cumsum(~watched|np.r_[True,groups[1:]!=groups[:-1]])
    ordered = [e for e in events if e.kind in ("pass","shot","won","goal","control","lost","clearance")]
    for i,e in enumerate(ordered):
        if e.kind!="pass":
            continue
        e.data.pop("future_shot",None)
        if (e.outcome not in (SUCCESS,FAILURE) or e.side is None or
                not watched[e.start] or segments[e.start]!=segments[e.end]):
            continue
        if e.outcome==FAILURE:
            e.data["future_shot"] = 0
            continue
        until=seconds[e.start]+8.
        cursor=e.end
        receiver=e.data.get("receiver_slot")
        if receiver is None or receiver//11!=e.side:
            continue
        for j in range(i+1,len(ordered)):
            other=ordered[j]
            if other.start<e.end:
                # The losing side of the initiating pass is already settled.
                if other.kind=="control" and other.end<=e.start:
                    continue
                break
            if segments[other.start]!=segments[e.start] or other.start>cursor+1:
                break
            if other.kind=="goal" or other.side is None or other.kind=="clearance":
                break
            if other.side!=e.side:
                if other.kind in ("control","won"):
                    e.data["future_shot"]=0
                break
            if other.slot!=receiver:
                break
            if other.kind=="shot":
                if other.outcome in (SUCCESS,FAILURE):
                    e.data["future_shot"]=int(seconds[other.start]<=until)
                break
            if other.outcome==UNKNOWN:
                break
            if other.kind=="lost" or (other.kind=="pass" and other.outcome==FAILURE):
                e.data["future_shot"]=0
                break
            if other.kind=="pass":
                receiver=other.data.get("receiver_slot")
                if receiver is None or receiver//11!=e.side:
                    break
            cursor=max(cursor,other.end)
            end=min(cursor,int(np.searchsorted(seconds,until,side="left")))
            if segments[end]!=segments[e.start]:
                break
            if seconds[cursor]>until and other.kind in ("pass","control"):
                e.data["future_shot"]=0
                break


def _geo_xg(p):
    """Physically grounded distance + goal-angle xG prior before empirical calibration matures."""
    from math import atan2, exp, hypot
    x, y = float(p[0]), float(p[1])
    dx = max(0.5, 105.0 - x)
    dy = abs(y - 34.0)
    dist = hypot(dx, dy)
    a1 = atan2(37.66 - y, dx)
    a2 = atan2(30.34 - y, dx)
    angle = abs(a1 - a2)
    logit = -2.05 + 3.25 * angle - 0.105 * dist
    return max(0.01, min(0.85, 1.0 / (1.0 + exp(-logit))))


def _geo_xt(p):
    """Smooth pitch-threat prior (Karun Singh style) before empirical calibration matures."""
    from math import exp
    x, y = float(p[0]), float(p[1])
    nx = max(0.0, min(1.0, x / 105.0))
    cy = abs(y - 34.0) / 34.0
    # Base progression curve + Zone 14 / penalty box threat peak
    base = 0.004 + 0.022 * (nx ** 2.4)
    box = 0.22 * exp(-(((105.0 - x) / 14.0) ** 2) - ((cy / 0.38) ** 2))
    halfspace = 0.045 * exp(-(((88.0 - x) / 16.0) ** 2) - ((cy / 0.55) ** 2))
    return max(0.003, min(0.32, base + box + halfspace))


class Models:
    def __init__(self, blocks):
        self.by_type = {}
        self.summary = {}
        samples={int(mid):rows for mid,rows in blocks.items()}
        for name in ("chances","controls"):
            fit=Calibration(samples,name)
            self.by_type[name] = fit
            self.summary[name] = fit.summary

    def is_calibrated(self, name):
        return bool(self.summary.get(name, {}).get("available", False))

    def estimate(self, name, mid, p, *, allow_prior=False):
        if not valid(p):
            return None
        if self.summary[name]["available"]:
            return self.by_type[name].predict(mid, p)
        if not allow_prior:
            return None
        return _geo_xg(p) if name == "chances" else _geo_xt(p)

    def amounts(self, mid, kind, outcome, details, *, allow_prior=False):
        if outcome == UNKNOWN:
            return {}
        origin = details.get("origin")
        if kind == "shot":
            cal = self.is_calibrated("chances")
            value = self.estimate("chances", mid, origin, allow_prior=allow_prior)
            if value is None:
                return {}
            out = dict(xg=value)
            if not cal:
                out["is_prior_estimate"] = True
            return out
        if kind != "pass":
            return {}
        destination = details.get("destination")
        if not valid(destination):
            return {}
        cal = self.is_calibrated("controls")
        start = self.estimate("controls", mid, origin, allow_prior=allow_prior)
        if outcome == FAILURE:
            destination = [105 - destination[0], 68 - destination[1]]
        end = self.estimate("controls", mid, destination, allow_prior=allow_prior)
        if start is None or end is None:
            return {}
        raw = (end if outcome == SUCCESS else -end) - start
        out = dict(xt=raw, xt_created=max(0., raw), xt_conceded=max(0., -raw))
        if not cal:
            out["is_prior_estimate"] = True
        return out
