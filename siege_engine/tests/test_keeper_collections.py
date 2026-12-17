"""High-confidence independent keeper collection proofs and adverse cases."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest

import numpy as np

from siege_engine.scouting import keeper_collections as kc
from siege_engine.scouting.attribution import Attribution
from siege_engine.scouting.events import Analyse, Spell
from siege_engine.scouting.run import major
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import (
    AIR, CAMERA, CAMERA_OK, CUT, ESTIMATE, LIVE, ORIGIN, RADAR, SCALE, Timeline,
)
from siege_engine.vision.observations import Observations


T = 23


def sample(kind, sign=1):
    """Known three-dimensional flight or low rolling approach on a registered camera."""
    n = 43
    i = np.arange(n)
    cfg = dict(clock="presentation", vod="fixture", origin_pts=0)
    obs = Observations.empty(9, n, [1, 30], **cfg)
    obs.live[:] = True
    obs.pts[:] = np.arange(n*5)
    tr = Timeline.empty(9, obs.pts[2::5].copy(), [1, 30], **cfg)
    tr.flags[:] = LIVE | CAMERA_OK
    tr.source[:] = RADAR
    tr.source[:, 0] = CAMERA
    tr.sigma[:] = 5
    tr.camera[:] = [19. if sign > 0 else 86., 34., .155, .4, .001225, .43]
    sweep = kind == "sweep"
    dt = np.clip(i-T+11, 0, 13)
    for j in range(22):
        if j == 0:
            x = 11.+np.minimum(dt, 9)*.74 if sweep else 1.4+.2*np.sin(i*.4)
            y = 33.9+.3*np.sin(i*.48)
        elif j == 11:
            x, y = 101., 34.+.4*(i % 3)
        elif j == 12 and sweep:
            x, y = 42.8-1.42*dt, 37.5-.14*dt
        else:
            x = 22.+(j % 5)*4.5+33.*(j//11)
            y = (6. if j % 11 < 6 else 53.)+1.5*(j % 5)+.72*(i % 2)
        tr.xy[:, j, 0] = x
        tr.xy[:, j, 1] = y
    z = np.zeros(n)
    tr.xy[:, 22] = tr.xy[:, 0]+[.4, .15]
    if sweep:
        # A decelerating approach and a goalkeeper moving to meet it.
        u = np.arange(T-11, T)
        seconds = (u-T)/6.
        tr.xy[u, 22, 0] = 16.65-6.1*seconds+3.8*seconds**2
        tr.xy[u, 22, 1] = 34.2-2.5*seconds+1.15*seconds**2
        tr.xy[T:T+3, 22] = tr.xy[T:T+3, 0]+[.25, .15]
        tr.source[:, 22] = CAMERA
    else:
        u = np.arange(T-8, T)
        tr.xy[u, 22, 0] = np.array([16, 14, 13, 11, 10, 8, 7, 5])*SCALE[0]
        tr.xy[u, 22, 1] = np.arange(81, 52, -4)*SCALE[1]
        z[u] = 4.-4.7*((u-T+4.5)/6.)**2
        tr.flags[u] |= AIR
        tr.z[u] = z[u]
    if sign < 0:
        tr.xy[:] = np.array([105., 68.])-tr.xy
    obs.radar[:, :23, :2] = np.rint(tr.xy/SCALE+ORIGIN)
    obs.radar[:, :11, 2] = 238
    obs.radar[:, 11:22, 3] = 238
    obs.radar[:, 22, 4] = 250
    markers = (obs.radar[:, :23, :2]-ORIGIN)*SCALE
    tr.xy[:, 1:22] = markers[:, 1:22]
    if not sweep:
        tr.xy[:, 22] = markers[:, 22]
    obs.bodies[:, :22, :2] = project(tr.xy[:, :22], np.zeros((n, 22)), tr.camera[:, None])
    obs.bodies[:, :22, 2:4] = [32., .95]
    pos = project(tr.xy[:, 22], z, tr.camera)
    obs.ball[:, 0, :2] = np.repeat(pos, 5, axis=0)
    obs.ball[:, 0, 2] = .94
    roster = {100+j: dict(side=j//11, role="GK" if j % 11 == 0 else "CB") for j in range(22)}
    identity = Attribution(tr, roster)
    v = Analyse(tr, identity, orientation=0, observations=obs)
    # Isolate the collection pass. Fix one independently classified contact
    # after the actual projection, player attribution and optical passes.
    v.spells = [Spell(T, T+2, 0, 3)]
    v.owner[:] = -1
    v.owner[T:T+3] = 0
    v.contact[:] = v.owner
    v.trace.owner[:] = -1
    v.redirects[:] = False
    v.impulses = {}
    v.threats = v.arrivals = v.team_attempts = ()
    v.make("control", T, T+2, 0, "observed", "grounded_control", samples=3)
    return v

class CollectionProofTests(unittest.TestCase):
    def assert_abstains(self, v):
        before = list(v.events)
        self.assertEqual(kc.annotate(v), 0)
        self.assertEqual(v.events, before)

    def test_both_pitches_preserve_personal_proof_and_preexisting_event(self):
        for kind in ("claim", "sweep"):
            for sign in (-1, 1):
                with self.subTest(kind=kind, sign=sign):
                    v = sample(kind, sign)
                    prior = v.events[0]
                    self.assertEqual(kc.annotate(v), 1)
                    self.assertIs(v.events[0], prior)
                    event = v.events[1]
                    self.assertEqual(event.kind, kind)
                    self.assertEqual(event.reason, "descending_cross_held" if kind == "claim"
                                     else "free_ball_swept")
                    self.assertEqual((event.start, event.end, event.outcome), (T, T+2, "success"))
                    self.assertEqual(event.credits, prior.credits)
                    self.assertEqual(event.credits["actor"].tier, 2)
                    self.assertIsNone(major(event, v.identity.roster))
                    proof = event.data["collection"]
                    self.assertEqual(proof["method"], kc.REVISION)
                    self.assertEqual(proof["contacts"], [T, T+1, T+2])
                    self.assertEqual(len(proof["hud_clock"]), 3)
                    self.assertGreaterEqual(len(proof["independent_depth"]), 3)
                    self.assert_abstains(v)

    def test_holdout_ball_points_need_independent_physical_checks(self):
        v = sample("sweep")
        # No modelled point may enter the fit or provide the two contacts.
        v.direct[[T-3, T+1], 22] = False
        v.track.source[[T-3, T+1], 22] = ESTIMATE
        v.owner[T+1] = -1
        v.optical.quality[5*(T-3)+2] = 0.
        v.optical.quality[5*(T+1)+2] = 0.
        self.assertEqual(kc.annotate(v), 1)
        p = v.events.pop().data["collection"]
        self.assertEqual(p["contacts"], [T, T+2])
        self.assertEqual(p["held_out_markers"][0][:2], (T-3, 22))
        v.obs.radar[T-3, 22, 4] = 0
        self.assert_abstains(v)
        v.obs.radar[T-3, 22, 4] = 250
        v.optical.quality[5*(T+1):5*(T+2)] = 0.
        self.assert_abstains(v)

    def test_unknown_keeper_or_unverified_role_cannot_be_filled(self):
        for change in ("withdrawn", "different_side", "no_keeper", "two_keepers", "no_control",
                       "fragment", "assignment", "simultaneous", "absent", "late_cue"):
            with self.subTest(change=change):
                v = sample("claim")
                identity = v.identity
                row = identity.roster[100]
                credit = identity.at(T, 0)
                if change == "withdrawn":
                    row["withheld"] = True
                elif change == "different_side":
                    row["side"], identity.roster[111]["side"] = 1, 0
                elif change == "no_keeper":
                    row["role"] = "CB"
                elif change == "two_keepers":
                    identity.roster[101]["role"] = "GK"
                elif change == "no_control":
                    v.events.clear()
                elif change == "fragment":
                    identity.index[T-3, 0] = -1
                elif change == "assignment":
                    identity.credits[T-5, 0] = replace(credit, uid=101)
                elif change == "simultaneous":
                    identity.credits[T-4, 1] = replace(credit, slot=1)
                elif change == "absent":
                    identity.credits.pop((T+2, 0))
                else:
                    other = replace(credit, tick=T+8)
                    identity.credits[T, 0] = other
                    v.events[0].credits["actor"] = other
                self.assert_abstains(v)

    def test_vetoes_for_competition_and_interrupted_or_stale_clocks(self):
        for change in ("cut", "phase", "live", "ball", "dispute", "body", "pts", "hud", "foot",
                       "direction", "other_touch", "header", "unseen_rival", "misregistered"):
            with self.subTest(change=change):
                v = sample("claim")
                if change == "cut":
                    v.track.flags[T-2] |= CUT
                elif change == "phase":
                    v.obs.cut[T] = True
                elif change == "live":
                    v.obs.live[T+1] = False
                elif change == "ball":
                    v.track.disputes[T-4] |= 1 << 22
                elif change == "dispute":
                    v.track.disputes[T] |= 1
                elif change == "body":
                    v.obs.bodies[T, 0, 3] = 0.
                elif change == "pts":
                    v.obs.pts[5*T+2] += 1
                elif change == "hud":
                    v.obs.radar[T, :, 2:4] = 0
                elif change == "foot":
                    v.direct[T, 0] = False
                elif change == "direction":
                    v.identity.direction[T-2] *= -1
                elif change == "other_touch":
                    v.trace.owner[5*T-3] = 2
                elif change == "header":
                    v.xy[T-1, 12] = v.xy[T-1, 22]
                elif change == "unseen_rival":
                    v.physical[T-1, 15] = False
                else:
                    v.optical.radar_ok[T-2] = False
                self.assert_abstains(v)

    def test_central_lob_spurious_depth_and_competing_ray(self):
        for change in ("central", "flat", "missing", "competing", "on_target", "rebound"):
            with self.subTest(change=change):
                v = sample("claim")
                if change == "central":
                    v.xy[T-8, 22, 1] = 49.
                elif change == "flat":
                    v.track.z[T-8:T] = 0.
                elif change == "missing":
                    v.optical.quality[5*(T-4)+2] = 0.
                elif change == "competing":
                    frame = 5*(T-3)+2
                    v.optical.quality[frame, 1] = .96
                    v.optical.floor[frame, 1] = v.optical.floor[frame, 0]+[.3, .1]
                elif change == "on_target":
                    v.threats = (SimpleNamespace(first=T-3, last=T),)
                else:
                    v.xy[T+2, 22] += [1.8, .25]
                self.assert_abstains(v)
        p = np.c_[np.arange(12., 3., -1), np.arange(12., 3., -1)*1.95+35.]
        self.assertFalse(kc._off_target(p))

    def test_sweep_requires_pursuit_advancement_and_free_ball(self):
        for change in ("backpass", "no_chaser", "stationary", "ambiguous", "contact", "early_claim"):
            with self.subTest(change=change):
                v = sample("sweep")
                if change == "backpass":
                    v.spells.insert(0, Spell(T-16, T-14, 3, 3))
                elif change == "no_chaser":
                    v.direct[T-11:T+1, 12] = False
                elif change == "stationary":
                    v.xy[T-11:T, 0] = v.xy[T, 0]
                elif change == "ambiguous":
                    v.track.sigma[T-2, 0] = 15
                elif change == "contact":
                    v.direct[T, 22] = False
                else:
                    v.owner[T-4] = 4
                self.assert_abstains(v)

    def test_no_second_credit_when_a_save_or_other_action_exists(self):
        for kind in ("save", "shot", "claim", "sweep", "clearance"):
            with self.subTest(kind=kind):
                v = sample("claim")
                v.make(kind, T-1, T, 0, "observed", "prior")
                self.assert_abstains(v)
