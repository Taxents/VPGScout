"""Shot-local possession inference and a single outcome for every control.

The 22 player states compete against four non-player states. Only the unique
measured player is eligible at any tick. This lets the dynamic program work
with five columns, while transitions still distinguish all 26 states. A
sequence can reject a fly-by but cannot create a touch or decide a name.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..tracking.timeline import AIR
from . import continuity,touch_evidence


LOOSE, CONTEST, FLIGHT, UNSEEN = range(22, 26)
_NONPLAYER = ("loose", "contested", "flight", "unobserved")
UNRESOLVED = frozenset(("unobserved_cut", "unobserved_gap", "uncertain_contact",
                        "unverified_release", "unobserved_end", "unresolved_return"))


@dataclass(frozen=True)
class Path:
    states: np.ndarray
    margin: np.ndarray
    barrier: np.ndarray

    def summary(self):
        counts = np.bincount(self.states, minlength=26)
        return dict(held=int(counts[:22].sum()),
                    **{name:int(counts[i]) for i,name in enumerate(_NONPLAYER, 22)})


def transitions():
    """Neutral to club and identity. Changing boots costs more than releasing."""
    score = np.full((26, 26), -.17)
    score[:22, :22] = -.86
    score[22:, 22:] = -.06
    score[LOOSE, FLIGHT] = score[FLIGHT, LOOSE] = .08
    np.fill_diagonal(score, .45)
    score[LOOSE, LOOSE] = .12
    score[CONTEST, CONTEST] = .12
    score[FLIGHT, FLIGHT] = .21
    score[UNSEEN] = 0.
    score[:, UNSEEN] = 0.
    return score


def viterbi(states, emission, reset):
    """Max-score path and gap to the best alternative path through each tick.

    Invalid transitions never cross a recording cut. Margins are differences
    of scores, never confidence probabilities. Ties use fixed column order.
    """
    if (states.ndim != 2 or states.shape != emission.shape or reset.shape != (len(states),)
            or not len(states) or states.shape[1] < 2 or states.dtype.kind not in "ui"
            or states.min() < 0 or states.max() >= 26 or not np.isfinite(emission).all()):
        raise ValueError("Invalid possession lattice")
    cost = transitions()
    paired = cost[states[:-1, :, None], states[1:, None, :]]
    paired[reset[1:].astype(bool)] = 0.
    f = np.empty_like(emission, dtype=np.float64)
    f[0] = emission[0]
    ptr = np.zeros_like(states, dtype=np.uint8)
    for i, step in enumerate(paired):
        scores = f[i, :, None] + step
        ptr[i+1] = scores.argmax(0)
        f[i+1] = emission[i+1] + scores.max(0)
        if reset[i+1]:
            f[i+1] = emission[i+1]
    best = np.empty(len(states), dtype=np.intp)
    best[-1] = f[-1].argmax()
    back = np.zeros(states.shape[1])
    for i in range(len(best)-2, -1, -1):
        if reset[i+1]:
            back.fill(0.)
            best[i] = f[i].argmax()
        else:
            best[i] = ptr[i+1, best[i+1]]
            back = (paired[i] + (back + emission[i+1])[None, :]).max(1)
            f[i] += back
    rows = np.arange(len(states))
    value = f[rows, best].copy()
    f[rows, best] = -np.inf
    return states[rows, best], np.maximum(0., value - f.max(1))


def decode(track, ground, trace=None, *, rejected=None, impulses=None):
    """Weigh a close foot against a freely moving ball on both sides of contact."""
    owner, contested = ground
    n = len(track.pts)
    if owner.shape != (n,) or contested.shape != (n,) or ((owner < -1) | (owner > 21)).any():
        raise ValueError("Contact observations do not match timeline")
    hidden = track.blocked | track.ball_disputed | ~track.supported[:, 22]
    if rejected is not None:
        hidden |= rejected
    reset = track.boundaries | hidden
    reset[1:] |= hidden[:-1]
    high = ~hidden & (((track.flags & AIR) != 0) | (track.z > .60))
    clash = ~hidden & ~high & contested
    open_play = ~(hidden | high | clash)
    measured = track.direct[:, 22] & open_play
    # Invalid player entries carry a finite sentinel and can never win.
    possible = np.empty((n, 5), np.uint8)
    possible[:, 0] = np.maximum(0, owner)
    possible[:, 1:] = np.arange(22, 26)
    local = np.full((n, 5), -1e6)
    local[measured, 1] = .10
    local[clash, 2] = 1.
    local[high, 3] = 1.
    local[hidden | (open_play & ~measured), 4] = 1.
    times = np.flatnonzero(measured & (owner >= 0))
    slots = owner[times]
    if len(times):
        ball = track.xy[:, 22]
        relative = ball[times] - track.xy[times, slots]
        near = np.linalg.norm(relative, axis=1)
        # Compare metres per second using the original presentation clock.
        # Motion on the opposite side of a cut is not usable even as context.
        slip = np.full((2, len(times)), np.inf)
        speed = slip.copy()
        clock = track.time
        direct = track.direct
        for i, delta in enumerate((-1, 1)):
            u = np.clip(times + delta, 0, n-1)
            dt = np.abs(clock[u]-clock[times])
            use = ((dt >= .075) & (dt <= .255) & ~reset[np.maximum(times, u)]
                   & direct[u, 22] & direct[u, slots] & ~high[u]
                   & (((track.disputes[u] >> slots) & 1) == 0))
            speed[i, use] = np.linalg.norm(ball[u[use]]-ball[times[use]], axis=1)/dt[use]
            other = ball[u] - track.xy[u, slots]
            slip[i, use] = np.linalg.norm(other[use]-relative[use], axis=1)/dt[use]
        speed, slip = speed.min(0), slip.min(0)
        moving = np.isfinite(speed)
        # Fully measured local controls need no text or controller evidence.
        # A fast crossing with no matching foot velocity favors LOOSE.
        quality = 1.65 - .53 * near
        slip_cost = np.zeros(len(times))
        slip_cost[moving] = .16*np.clip(slip[moving]-4.5, 0., 12.)
        fast = np.zeros(len(times))
        fast[moving] = .11*np.clip(speed[moving]-7., 0., 11.)
        # A first touch can slow a ball between samples. If the measured
        # relative position stays close over the next pair, do not treat
        # the full incoming pass speed as slip at the instant of receipt.
        together = np.zeros(len(times),bool)
        for delta in (-2,2):
            u = np.clip(times+delta,0,n-1)
            mid = (u+times)//2
            follow = ((np.abs(times-u)==2) & (owner[u]==slots) & measured[u]
                      & open_play[mid] & ((owner[mid]<0)|(owner[mid]==slots))
                      & ~reset[np.maximum(times,mid)] & ~reset[np.maximum(u,mid)]
                      & (np.abs(clock[u]-clock[times])<=.40))
            other = ball[u]-track.xy[u,slots]
            together |= follow & (np.linalg.norm(other-relative,axis=1)<1.50)
        cost = slip_cost+fast
        cost[together]=np.minimum(cost[together],.20)
        if impulses is not None:
            # A camera-measured trap or redirect can have fast legs on
            # both sides. A mere crossing has no such impulse. This can
            # only support the unique already-measured 6 Hz foot.
            if impulses.shape!=(n,):
                raise ValueError("Impulse clock does not match timeline")
            turn=impulses[times]==slots
            cost[turn]=np.minimum(cost[turn],.20)
            quality[turn]+=.48
        if trace is not None:
            if len(trace.owner) != 5*n:
                raise ValueError("Contact phases do not match timeline")
            phases = trace.owner.reshape(n, 5)[times]
            support = (phases == slots[:, None]).sum(1)
            others = ((phases != slots[:, None]) & (phases >= 0)).sum(1)
            # Confirmed tight camera contacts at 15 or 30 Hz distinguish
            # a trap/redirect from a rapidly moving ball passing a runner.
            clean = others==0
            cost[clean & (support>=2)] *= .25
            quality += np.where(clean, np.minimum(support,2)*.48, .0)
            conflict = times[others >= 2]
            local[conflict, 1] = -1e6
            local[conflict, 2] = 1.
            clash[conflict] = True
        local[times, 0] = np.where(clash[times], -1e6, quality-cost)
    chosen, gap = viterbi(possible, local, reset)
    # A marginally ambiguous nearest foot is never the endpoint of a pass.
    ambiguous = (chosen < 22) & (gap < .20)
    chosen[ambiguous] = UNSEEN
    return Path(chosen, gap, hidden | clash | high | ambiguous)


def classify(view, spell, nxt, actions, *, evidence=None):
    """Resolve the departure without relabelling a transfer as attempted pass.

    A measured next holder establishes which side next had the ball. Intent,
    pressure and responsibility still require their own positive evidence.
    An exit, finish or controlled carry is a distinct terminal, not a transfer.
    """
    t, j = spell.last, spell.slot
    last = next((e for e in actions if e.kind in ("pass", "clearance", "shot")
                 and (e.slot == j or (e.slot is None and e.data.get("actor_withheld")))
                 and abs(e.start-t) <= 1), None)
    if last:
        if last.kind == "pass" and last.reason == "inaccurate_pass_out":
            return "inaccurate_pass_out", last.end
        if last.kind == "pass" and last.outcome in ("success", "failure"):
            return ("completed_pass" if last.outcome == "success" else "intercepted_pass"), last.end
        if last.kind == "clearance":
            return "clearance", last.end
        if last.kind == "shot" and last.outcome in ("success", "failure"):
            return "shot", last.end
        return "unverified_release", last.end
    if any(e.kind == "lost" and e.slot == j and e.reason == "controlled_takeaway"
           and e.start == t for e in actions):
        return "tackle_lost", nxt.first if nxt else t
    if not nxt:
        if t+1 == view.n:
            return "unobserved_end", t
        return "unobserved_cut", t
    b, k = nxt.first, nxt.slot
    if b <= t or b-t > 28 or not view.continuous(t,b):
        return "unobserved_gap", t
    if (not view.direct[[t,b],22].all() or not view.direct[t,j] or not view.direct[b,k]
            or view.intervening(t,b,j,k)):
        return "uncertain_contact", b
    if j//11!=k//11:
        physical=view.exchange.between(t,b,j,k)
        if physical:
            if evidence is not None:
                evidence["exchange"]=physical.audit()
            if physical.kind=="conflict":
                return "uncertain_contact", b
    interior = view.path.states[t+1:b]
    if np.any((interior < 22) & (interior != j) & (interior != k)):
        return "uncertain_contact", b
    if (np.any(interior == UNSEEN) or np.any(interior == CONTEST)
            or not view.direct[t:b+1,22].all()):
        if (j==k and not np.any(interior==CONTEST) and not np.any(interior==FLIGHT)
                and (t,j) not in view.edges.releases and (b,k) not in view.edges.arrivals
                and (proof:=touch_evidence.carry(view,t,b,j))):
            if evidence is not None:
                evidence["carry"]=proof
            return "carry_retained", b
        if (not np.any(interior==CONTEST) and not np.any(interior==FLIGHT)
                and (proof:=continuity.prove(view,t,b,j,k))):
            if evidence is not None:
                evidence["source_link"]=proof
            if j==k:
                return "carry_retained", b
            return ("teammate_reception" if j//11==k//11 else "opponent_reception"), b
        return "uncertain_contact", b
    if j == k:
        if (b-t > 6 or not view.identity.follows(t,b,j) or not view.known[t:b+1,j].all()
                or np.any(interior == FLIGHT)
                or np.any(np.linalg.norm(view.xy[t:b+1,j]-view.xy[t:b+1,22],axis=1) > 2.8)):
            return "unresolved_return", b
        return "carry_retained", b
    return ("teammate_reception" if j//11 == k//11 else "opponent_reception"), b


def bind(view, touch, spell, nxt, actions):
    result, end = classify(view, spell, nxt, actions, evidence=touch.data)
    touch.data.update(control_result=result, result_tick=int(end))
    if result in ("completed_pass", "teammate_reception"):
        touch.data["next_control"] = "teammate"
    elif result in ("intercepted_pass", "opponent_reception", "tackle_lost"):
        touch.data["next_control"] = "opponent"
    else:
        touch.data["next_control"] = "unclear"
