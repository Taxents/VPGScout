"""Only an actual, synchronized keeper hold can establish a catch."""
from __future__ import annotations

from dataclasses import replace
import unittest

import numpy as np

from siege_engine.scouting import keeper_holds as kh
from siege_engine.scouting.attribution import Attribution
from siege_engine.scouting.events import Analyse
from siege_engine.scouting.goal_motion import Arrival, _depth
from siege_engine.scouting.strikes import Threat
from siege_engine.tracking.ball_flight import project
from siege_engine.tracking.timeline import ORIGIN, RADAR, SCALE
from siege_engine.tests.test_keeper_collections import T, sample


def held(sign=1):
    """Known rays before, during and after a moving goalkeeper's contact."""
    base = sample("claim", sign)
    tr, obs = base.track, base.obs
    n = len(tr.pts)
    k = np.arange(T-3, T+3)
    tr.flags[:] = tr.flags[0]
    tr.z[:] = np.nan
    # Other players keep moving. An adjacent HUD exposure cannot qualify.
    tr.xy[:, 1:22, 1] += sign*1.4*(np.arange(n)[:, None] % 2)
    foot = np.array([[2.6, 36.9], [2.8, 36.1], [3.2, 35.9], [3.9, 35.38],
                     [4.16, 34.75], [4.76, 34.6]])
    path = np.array([[20, 66], [15, 61], [8, 57], [8, 55], [8, 54], [9, 54]])*SCALE
    if sign < 0:
        foot = np.array([105., 68.])-foot
        path = np.array([105., 68.])-path
    tr.xy[k, 0] = foot
    tr.xy[k, 22] = path
    tr.source[k, 22] = RADAR
    tr.disputes[T-1:T+2] |= 1 << 22
    obs.radar[:, :23, :2] = np.rint(tr.xy/SCALE+ORIGIN)
    tr.xy[:, 1:22] = (obs.radar[:, 1:22, :2]-ORIGIN)*SCALE
    obs.bodies[:, :22, :2] = project(tr.xy[:, :22], np.zeros((n, 22)), tr.camera[:, None])
    obs.ball.fill(0.)
    launch = 5*(T-2)+2
    contact = 5*T+2
    finish = 5*(T+2)+2
    first = launch-1
    frames = np.arange(first, finish+1)
    centres = k*5+2
    world = np.stack([np.interp(frames, centres, x) for x in path.T], 1)
    height = np.interp(frames, centres, [.2, .8, 1.40, 1.28, 1.2, 1.14])
    obs.ball[frames, 0, :2] = project(world, height, tr.camera[0])
    obs.ball[frames, 0, 2] = .94
    identity = Attribution(tr, base.identity.roster)
    v = Analyse(tr, identity, orientation=0, observations=obs)
    lens = v.optical
    frames = np.arange(first, contact-4)
    refs = tuple((int(f), 0) for f in frames)
    depth = _depth(lens, obs, frames, np.zeros(len(frames), dtype=int))
    a, b = frames[0], frames[-1]
    incoming = (lens.floor[b, 0]-lens.floor[a, 0])/(lens.times[b]-lens.times[a])
    m = Arrival(-sign, T-2, T-1, int(a), int(b), float(lens.times[a]), float(lens.times[b]),
                "lost", tuple(incoming), None, tuple(lens.floor[a, 0]), tuple(lens.floor[b, 0]),
                refs, (), .08, depth, 0, (27., 36.), 1., False, True)
    v.threats = (Threat(1, m, refs, None),)
    v.arrivals = v.team_attempts = ()
    v.owner[:] = -1
    v.owner[T+2] = 0
    v.contact[:] = -1
    v.trace.owner[:] = -1
    v.redirects[:] = False
    v.impulses = {}
    return v

class ObservedCatchTests(unittest.TestCase):
    def assert_rejects(self, v):
        initial = list(v.events)
        self.assertEqual(kh.annotate(v), 0)
        self.assertEqual(v.events, initial)

    def test_only_confirmed_player_and_ball_contact_gets_credit(self):
        for sign in (-1, 1):
            with self.subTest(sign=sign):
                v = held(sign)
                old = dict(v.identity.credits)
                self.assertEqual(kh.annotate(v), 1)
                event, = v.events
                self.assertEqual((event.kind, event.start, event.end, event.outcome),
                                 ("catch", T+2, T+2, "observed"))
                self.assertEqual(event.credits, {"actor": old[T+2, 0]})
                self.assertEqual(old, v.identity.credits)
                self.assertEqual(set(event.data), {"hold"})
                proof = event.data["hold"]
                self.assertEqual(proof["method"], kh.REVISION)
                self.assertGreaterEqual(len(proof["rays"]), 7)
                self.assertGreaterEqual(len(proof["arrest"]), 3)
                self.assertEqual(proof["last"], T+2)
                self.assert_rejects(v)

    def test_untyped_retention_does_not_depend_on_disputed_positions(self):
        v = held()
        v.xy[T-1:T+2, 22] = np.nan
        self.assertEqual(kh.annotate(v), 1)
        v.events.clear()
        v.track.disputes[T+2] |= 1 << 22
        self.assert_rejects(v)

    def test_no_scope_for_ambiguous_goalkeepers(self):
        for reason in ("roster", "withdrawn", "alias", "stale", "missing", "cut", "phase",
                       "same_account", "conflict", "colour", "collision", "dispute"):
            with self.subTest(reason=reason):
                v = held()
                identity = v.identity
                c = identity.at(T, 0)
                if reason == "roster":
                    identity.roster[102]["role"] = "GK"
                elif reason == "withdrawn":
                    identity.roster[100]["withheld"] = True
                elif reason == "alias":
                    identity.roster[100]["role"] = "CB"
                elif reason == "stale":
                    identity.credits[T, 0] = replace(c, tick=T-8)
                elif reason == "missing":
                    identity.credits.pop((T+1, 0))
                elif reason == "cut":
                    v.obs.cut[T] = True
                elif reason == "phase":
                    identity.direction[T+1] *= -1
                elif reason == "same_account":
                    identity.credits[T+2, 1] = replace(c, slot=1)
                elif reason == "conflict":
                    identity.credits[T+2, 0] = replace(c, uid=101)
                elif reason == "colour":
                    identity.roster[100]["side"], identity.roster[111]["side"] = 1, 0
                elif reason == "collision":
                    v.xy[T+1, 13] = v.xy[T+1, 0]
                else:
                    v.track.disputes[T+2] |= 1
                self.assert_rejects(v)

    def test_every_physical_leg_and_the_source_clock_are_required(self):
        for reason in ("timing", "shift", "competition", "rebound", "no_follow", "multiple",
                       "arrival_depth", "final_depth", "gap", "hand", "bearing", "duplicate",
                       "source", "role", "measurement", "other_foot", "handover"):
            with self.subTest(reason=reason):
                v = held()
                lens = v.optical
                hit, = v.threats
                f = 5*T+2
                if reason == "timing":
                    v.obs.pts[f] += 1
                elif reason == "shift":
                    v.obs.radar[:, :22] = np.roll(v.obs.radar[:, :22], 1, axis=0)
                elif reason == "competition":
                    v.trace.owner[f-1] = 4
                elif reason == "rebound":
                    v.owner[T-1] = 12
                elif reason == "no_follow":
                    v.obs.radar[T+1, 22, 4] = 0
                elif reason == "multiple":
                    v.obs.radar[T, 23] = v.obs.radar[T, 22]
                elif reason == "arrival_depth":
                    v.obs.radar[T-2, 22, 4] = 0
                elif reason == "final_depth":
                    v.obs.radar[T-1, 22, 4] = 0
                elif reason == "gap":
                    lens.quality[f-4:f] = 0
                elif reason == "hand":
                    lens.floor[f:f+11, 0] = v.xy[T, 0]
                elif reason == "bearing":
                    v.threats = (replace(hit, motion=replace(hit.motion, line_clear=True)),)
                elif reason == "duplicate":
                    v.threats = (hit, replace(hit))
                elif reason == "source":
                    v.obs.meta["match_id"] += 1
                elif reason == "role":
                    v.orientation = None
                elif reason == "measurement":
                    v.direct[T+2, 22] = False
                elif reason == "other_foot":
                    v.obs.bodies[T, 31] = v.obs.bodies[T, 0]
                else:
                    v.identity.index[T, 0] += 22
                self.assert_rejects(v)

    def test_no_cross_save_shot_or_release_value_is_inferred(self):
        for kind in ("catch", "claim", "save", "block", "sweep", "shot", "goal", "clearance"):
            with self.subTest(kind=kind):
                v = held()
                v.make(kind, T-4, T, 0, "observed", "prior")
                self.assert_rejects(v)
