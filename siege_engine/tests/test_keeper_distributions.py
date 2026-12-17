"""Fixture-scoped secondary keeper proof and its abstention boundaries."""
from dataclasses import replace
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.export import standalone
from siege_engine.publication import Decision, decide, publish
from siege_engine.scouting.attribution import Attribution
from siege_engine.tracking.occlusions import screened
from siege_engine.scouting.events import Event, UNKNOWN
from siege_engine.scouting.keeper_distributions import REVISION, attach
from siege_engine.scouting.run import compile_run, major
from siege_engine.store import install
from siege_engine.tracking.timeline import CAMERA, CAMERA_OK, CUT, LIVE, ORIGIN, RADAR, SCALE, Timeline
from siege_engine.vision.observations import Observations


TICK = 1477
START = TICK-1
END = START+4


def make_case():
    """An isolated four-tick camera fragment between two disputed returns."""
    n = 2520
    k = np.arange(n)
    meta = dict(origin_pts=0, clock="presentation", vod="trial")
    obs = Observations.empty(9, n, [1, 30], **meta)
    obs.live[:] = True
    obs.pts[:] = np.arange(n*5)
    tr = Timeline.empty(9, obs.pts[2::5].copy(), [1, 30], **meta)
    tr.flags[:] = LIVE | CAMERA_OK
    tr.flags[::120] |= CUT
    tr.disputes[::120] = 1
    tr.camera[:] = [52.5, 34, .24, .5, 0., 1.]
    tr.source[:] = RADAR
    tr.source[:, 0] = CAMERA
    tr.disputes[[START-1, END]] = 1
    # The twenty other outfield players supply two separate field-colour
    # models and time-specific HUD landmarks independent of the keeper.
    for j in range(22):
        side = j//11
        if j == 0:
            x, y = 21+np.abs(k % 10-5), 64
        elif j == 11:
            x, y = 200, 64+k % 2
        else:
            x, y = 59+5*(j % 11)+53*side, 26+(j*13) % 80+k % 2
        obs.radar[:, j, 0] = x
        obs.radar[:, j, 1] = y
        obs.radar[:, j, 2+side] = 250
        tr.xy[:, j] = (obs.radar[:, j, :2]-ORIGIN)*SCALE
        obs.bodies[:, j, :2] = [480., 270.]+(tr.xy[:, j]-[52.5, 34])/(.24*SCALE)
        obs.bodies[:, j, 2:4] = [32., .95]
        obs.bodies[:, j, 4:] = [25, 30, 200] if not side else [180, 30, 20]
    obs.bodies[:, 0, 4:] = [30, 170, 35]
    obs.bodies[:, 0, 5] += (k % 9-4)*4
    tr.xy[:, 22] = tr.xy[:, 0]+[.4, 0]
    roster = {100+j: dict(side=j//11, role="GK" if j % 11 == 0 else "CB") for j in range(22)}
    event = Event("pass", TICK, TICK+12, 0, UNKNOWN, "no_continuous_reception",
                  dict(intent="pass", release_speed=12.4))
    return tr.validate(), obs, roster, event


class KeeperDistributionTest(unittest.TestCase):
    def setUp(self):
        self.tr, self.obs, self.roster, self.event = make_case()

    def attempt(self):
        self.identity = Attribution(self.tr, self.roster)
        self.assertIsNone(self.identity.at(TICK, 0))
        return attach(self.tr, self.obs, self.identity, [self.event])

    def test_exact_ready_pass_only(self):
        before = dict(self.event.data)
        self.assertEqual(self.attempt()["credits"], 1)
        credit = self.event.credits["actor"]
        self.assertEqual((credit.uid, credit.slot, credit.tier, credit.kind), (100, 0, 2, "keeper_kit"))
        self.assertEqual((credit.tick, credit.identity_start, credit.identity_end), (TICK, START, END))
        self.assertEqual(self.event.outcome, UNKNOWN)
        self.assertEqual(self.event.data, before)
        self.assertIsNone(major(self.event, self.roster))
        self.assertEqual(credit.proof()["distribution"]["method"], REVISION)
        self.assertEqual(len(credit.proof()["distribution"]["hud_clock"]), 4)
        self.assertTrue(all(self.identity.at(t, 0).uid == 100 for t in range(START, END)))
        self.assertIsNone(self.identity.at(START-1, 0))
        self.assertIsNone(self.identity.at(END, 0))
        again = attach(self.tr, self.obs, self.identity, [self.event])
        self.assertEqual(again["credits"], 0)

    def test_source_shift_and_wrong_side(self):
        original = self.obs
        for change in (
                dict(pts=np.roll(original.pts, 5)), dict(bodies=np.roll(original.bodies, 1, axis=0)),
                dict(radar=np.roll(original.radar, 1, axis=0)),
                dict(radar=original.radar[:, :, [0, 1, 3, 2, 4]]),
                dict(meta={**original.meta, "vod": "different"}),
                dict(meta={**original.meta, "match_id": 12})):
            with self.subTest(field=next(iter(change))):
                self.obs = replace(original, **change)
                self.assertEqual(self.attempt()["credits"], 0)

    def test_ground_and_clock_checks_are_local(self):
        original = self.obs.radar.copy()
        self.obs.radar[TICK, 1:] = original[TICK-1, 1:]
        self.assertEqual(self.attempt()["credits"], 0)
        self.obs.radar[:] = original
        self.tr.xy[TICK, 0, 0] += .35
        self.assertEqual(self.attempt()["credits"], 0)

    def test_training_contamination_and_local_collision(self):
        bodies = self.obs.bodies.copy()
        self.obs.bodies[::2, 0, 4:] = [255, 0, 255]
        self.assertEqual(self.attempt()["credits"], 0)
        self.obs.bodies[:] = bodies
        self.obs.bodies[TICK, 0, 4:] = bodies[TICK, 1, 4:]
        self.assertEqual(self.attempt()["credits"], 0)
        self.obs.bodies[:] = bodies
        self.obs.bodies[TICK, 25] = bodies[TICK, 0]
        self.assertEqual(self.attempt()["credits"], 0)

    def test_withheld_ambiguous_or_misregistered_keeper(self):
        self.roster[100]["withheld"] = True
        self.assertEqual(self.attempt()["credits"], 0)
        self.roster[100]["withheld"] = False
        self.roster[101]["role"] = "GK"
        self.assertEqual(self.attempt()["credits"], 0)
        self.roster[101]["role"] = "CB"
        self.roster.pop(103)
        self.assertEqual(self.attempt()["credits"], 0)

    def test_single_competing_label_or_ambiguous_role_is_a_veto(self):
        x, y, h = self.obs.bodies[TICK, 0, :3]
        self.obs.reads = [dict(tick=TICK, kind="handle", uid=101, q=.98, x=float(x), y=float(y-h-19))]
        self.assertEqual(self.attempt()["credits"], 0)
        self.obs.reads = []
        self.tr.xy[TICK, 9] = self.tr.xy[TICK, 0]+[1., 1.]
        self.assertEqual(self.attempt()["credits"], 0)

    def test_no_save_or_unmeasured_release(self):
        self.event.kind = "save"
        self.assertEqual(self.attempt()["credits"], 0)
        self.event.kind = "pass"
        self.event.data["actor_withheld"] = True
        self.assertEqual(self.attempt()["credits"], 0)
        self.event.data.pop("actor_withheld")
        self.tr.disputes[TICK] |= 1 << 22
        self.assertEqual(self.attempt()["credits"], 0)
        self.tr.disputes[TICK] = 0
        self.tr.flags[TICK] |= CUT
        self.assertEqual(self.attempt()["credits"], 0)

    def context(self):
        return dict(mid=9, league="test", season="S20", date="2026-01-03",
                    teams=["A", "B"], score=(0, 0), sha="a"*64, roster=[
                        (uid, f"account_{uid}", "AB"[p["side"]], "", p["role"],
                         (uid-100) % 11, "4-4-2", 0, 0)
                        for uid, p in self.roster.items()])

    def compile(self, root, enabled, *, passed=True, blocked=()):
        # Freeze the earlier classifier. Membership and outcome of the release
        # are its responsibility, never a consequence of this evidence.
        frozen = replace(self.event, data=self.event.data.copy(), credits={})
        mock = SimpleNamespace(
            obs=screened(self.obs),
            build=lambda: [frozen] if passed else [], groups=np.cumsum(self.tr.boundaries),
            spells=[], pivots=[], impulses=[], arrivals=[], bearings=[], team_attempts=[], threats=[],
            path=SimpleNamespace(summary=lambda: {}))
        with patch("siege_engine.scouting.run.Analyse", return_value=mock):
            return compile_run(root, self.context(), self.tr, source="trial", source_type="local_file",
                               source_revision="b"*64, report_key="c"*64, orientation=0, cues=[],
                               observations=self.obs, status="PUBLISHED", blocked=blocked,
                               keeper_distributions=enabled)

    def test_revision_opt_in_is_distinct_even_if_nothing_changes(self):
        with tempfile.TemporaryDirectory() as root:
            original = self.compile(root, False, passed=False)
            trial = self.compile(root, True, passed=False)
            self.assertNotEqual(original.revision, trial.revision)
            self.assertEqual(original.events, trial.events)
            self.assertNotIn("keeper_distributions", json.loads(original.header[-1]))
            self.assertEqual(json.loads(trial.header[-1])["keeper_distributions"]["credits"], 0)
            self.assertTrue((Path(root)/original.header[15]).exists())
            self.assertTrue((Path(root)/trial.header[15]).exists())

    def test_projection_withdrawal_undo_and_standalone_audit(self):
        with tempfile.TemporaryDirectory() as root, closing(sqlite3.connect(":memory:")) as db:
            install(db)
            original = self.compile(root, False)
            trial = self.compile(root, True)
            held_before_compile = self.compile(root, True, blocked=(100,))
            self.assertEqual(held_before_compile.credits, [])
            self.assertNotEqual(trial.revision, original.revision)
            self.assertEqual(trial.events[0][3:], original.events[0][3:])
            self.assertEqual(original.credits, [])
            self.assertEqual(trial.credits[0][1:5], (100, "actor", 0, 2))
            with patch("siege_engine.publication.context", return_value=self.context()):
                publish(db, root, [trial])

            def report():
                with patch("siege_engine.export.context", return_value=self.context()):
                    file = standalone(db, root, 9, trial.revision)
                page = Path(file["file"]).read_text(encoding="utf-8")
                return json.loads(page.split("const d=", 1)[1].split(";\n", 1)[0])["events"][0][6]

            def card():
                return db.execute("""SELECT matches_observed,tier1_events,tier2_events
                                   FROM player_video_observations
                                   WHERE vpg_user_id=100 AND role_code='GK'
                                     AND league_slug='test' AND season='S20'""").fetchone()

            self.assertEqual(card(), (1, 0, 1))
            self.assertEqual(report()[0][:5], ["account_100", "actor", 0, START, END])
            metric = db.execute("""SELECT value,successes,failures,unresolved
                                 FROM video_metric_values WHERE vpg_user_id=100 AND role_code='GK'
                                 AND league_slug='test' AND metric='outlets'""").fetchone()
            self.assertEqual(metric, (None, 0, 0, 1))
            self.assertFalse(db.execute("SELECT 1 FROM player_highlights").fetchone())
            decide(db, Decision(9, 100, trial.revision, 0, True))
            self.assertIsNone(card())
            self.assertEqual(report(), [])
            previous = db.execute("SELECT max(id) FROM identity_holds").fetchone()[0]
            decide(db, Decision(9, 100, trial.revision, previous, False))
            self.assertEqual(card(), (1, 0, 1))
            self.assertEqual(report()[0][:5], ["account_100", "actor", 0, START, END])
