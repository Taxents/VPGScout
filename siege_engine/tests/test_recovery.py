"""Real process exits and atomic undo against a disposable migrated fixture library."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest

import av
import numpy as np

from siege_ai_v2.preservation import protected
from siege_ai_v2.queue_lease import worker_lock
from siege_engine import jobs
from siege_engine.publication import Conflict, Decision, decide, read_state
from siege_engine.release import duplicate
from siege_engine.store import connect, write, version, install, PROJECTION_VERSION
from .crash_child import STOP

MID, UID = 1658000, 859189


def state(c):
    # The generation on a rebuilt projection is intentionally monotonic.
    lengths = {"player_video_observations": -1, "active_video_credits": None,
               "video_metric_values": None, "video_events": None, "video_credits": None,
               "video_active": None, "player_highlights": None, "video_value_models": None,
               "video_event_values": None, "active_video_values": None}
    return {t:hashlib.sha256(repr(sorted((r[:n] for r in c.execute("SELECT * FROM " + t)),
                                         key=repr)).encode()).hexdigest() for t,n in lengths.items()}


def movie(p):
    with av.open(str(p), "w") as out:
        s = out.add_stream("mpeg4", rate=30)
        s.cctx.width, s.cctx.height, s.cctx.pix_fmt = 320, 180, "yuv420p"
        for i in range(25):
            frame = av.VideoFrame.from_ndarray(np.full((180,320,3), 10+i, np.uint8), format="rgb24")
            for packet in s.encode(frame):
                out.mux(packet)
        for packet in s.encode():
            out.mux(packet)


@unittest.skipUnless(os.environ.get("SIEGE_TEST_LIBRARY"), "requires a migrated fixture library")
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="studio-crash-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.capability = secrets.token_hex(16)
        (self.root / "test-only").write_text(self.capability)
        self.db = self.root / "test.sqlite"
        duplicate(Path(os.environ["SIEGE_TEST_LIBRARY"]), self.db)
        self.c = connect(self.db)
        self.addCleanup(self.c.close)
        install(self.c, self.db)
        self.rev = self.c.execute("SELECT revision_sha FROM video_active WHERE match_id=?", (MID,)).fetchone()[0]

    def count(self):
        return self.c.execute("SELECT count(*) FROM active_video_credits WHERE match_id=? AND vpg_user_id=?",
                              (MID, UID)).fetchone()[0]

    def test_crash_matrix(self):
        c = self.c
        recording = self.root / "test.mp4"
        movie(recording)
        pre = state(c), protected(c), version(c)
        for n, stage in enumerate(("decode", "solve", "commit")):
            with self.subTest(stage=stage):
                spec = dict(path=recording, start=n)
                job = jobs.submit(c, MID, **spec)
                i = job["id"]
                child = subprocess.run([sys.executable, "-B", "-m", "siege_engine.tests.crash_child",
                                        self.root, self.capability, stage, str(i), str(MID), str(UID)],
                                       timeout=60, capture_output=True)
                self.assertEqual(child.returncode, STOP, child.stderr.decode("utf8","replace"))
                self.assertEqual(c.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual((state(c), protected(c), version(c)), pre)
                token, detail = c.execute("SELECT token,detail FROM studio_video_jobs WHERE id=?", (i,)).fetchone()
                self.assertEqual(detail, stage)
                with worker_lock(self.db) as owner:
                    self.assertTrue(owner)
                    self.assertEqual(jobs.recover(c, owner), 1)
                    self.assertEqual(jobs.recover(c, owner), 0)
                    self.assertEqual(jobs.submit(c, MID, **spec), dict(id=i, state="QUEUED", existing=True))
                    retried = jobs.claim(c, owner, selected=i)
                    self.assertNotEqual(retried.token, token)
                    stale = jobs.Job(i, MID, token, retried.key, retried.spec)
                    with self.assertRaises(jobs.Cancelled):
                        stale.progress(c, 91, "stale")
                    with write(c):
                        retried.inputs(c)
                        retried.finish(c, "REVIEW", "interrupted test")
                    self.assertIsNone(jobs.claim(c, owner, selected=i))
                    self.assertTrue(jobs.submit(c, MID, **spec)["existing"])
                    self.assertIsNone(c.execute("""SELECT 1 FROM studio_video_jobs WHERE id=?
                            AND (token IS NOT NULL OR expires_utc IS NOT NULL)""", (i,)).fetchone())

    def test_projection_upgrade_atomic_with_active_withdrawal(self):
        c = self.c
        decide(c, Decision(MID, UID, self.rev, read_state(c, MID, UID)[0], True))
        target = state(c)
        before, rev = protected(c), version(c)
        with write(c):
            c.execute("DELETE FROM studio_data_version WHERE key='video_projection'")
            c.execute("UPDATE player_video_observations SET profile_json='{}'")
        stale = state(c)
        self.assertNotEqual(stale, target)
        # Interrupt after writing new projections, before the epoch commits.
        c.execute("""CREATE TEMP TRIGGER test_stop BEFORE INSERT ON studio_data_version
                     WHEN NEW.key='video_projection' BEGIN SELECT RAISE(ABORT,'stopped'); END""")
        import sqlite3
        with self.assertRaisesRegex(sqlite3.IntegrityError, "stopped"):
            install(c, self.db)
        self.assertEqual((state(c), protected(c), version(c)), (stale, before, rev))
        c.execute("DROP TRIGGER test_stop")
        install(c, self.db)
        self.assertEqual(version(c, "video_projection"), PROJECTION_VERSION)
        self.assertEqual((state(c), protected(c), version(c)), (target, before, rev+1))
        self.assertEqual(self.count(), 0)
        install(c, self.db)
        self.assertEqual((state(c), protected(c), version(c)), (target, before, rev+1))
        with write(c):
            c.execute("UPDATE studio_data_version SET val=val+1 WHERE key='video_projection'")
        with self.assertRaisesRegex(ValueError, "Incompatible video projection"):
            install(c, self.db)
        self.assertEqual((state(c), protected(c), version(c)), (target, before, rev+1))

    def test_atomic_withdrawal_and_duplicate(self):
        c = self.c
        initial = state(c)
        n = self.count()
        self.assertGreater(n, 0)
        prev, held = read_state(c, MID, UID)
        self.assertFalse(held)
        edit = Decision(MID, UID, self.rev, prev, True)
        decide(c, edit)
        self.assertEqual(self.count(), 0)
        self.assertEqual(state(c)["video_events"], initial["video_events"])
        for row in c.execute("SELECT profile_json FROM player_video_observations WHERE vpg_user_id=?", (UID,)):
            self.assertNotIn(MID, json.loads(row[0])["source"])
        self.assertFalse(c.execute("SELECT 1 FROM player_highlights WHERE vpg_user_id=? AND match_id=?",
                                   (UID, MID)).fetchone())
        with self.assertRaises(Conflict):
            decide(c, edit)
        decide(c, Decision(MID, UID, self.rev, read_state(c, MID, UID)[0], False))
        self.assertEqual(self.count(), n)
        self.assertEqual(state(c), initial)

    def test_local_change_pause_and_invalid_spec(self):
        c = self.c
        p = self.root / "test.mp4"
        movie(p)
        with self.assertRaises(ValueError):
            jobs.submit(c, MID, path="test.mp4")
        with self.assertRaises(ValueError):
            jobs.submit(c, MID, path=p, tags=["A", "A"])
        with self.assertRaises(ValueError):
            jobs.submit(c, MID, path=p, vod=12345678)
        with self.assertRaises(ValueError):
            jobs.submit(c, MID, vod="https://invalid.local/1234")
        job = jobs.submit(c, MID, path=p)
        with worker_lock(self.db) as owner:
            a = jobs.claim(c, owner, selected=job["id"])
            self.assertTrue(jobs.pause(c, a.id))
            with self.assertRaises(jobs.Cancelled):
                a.progress(c, 55, "late")
            self.assertTrue(jobs.pause(c, a.id, resume=True))
            b = jobs.claim(c, owner, selected=a.id)
            with p.open("ab") as f:
                f.write(b"x")
            with self.assertRaises(jobs.Cancelled), write(c):
                b.inputs(c)

    def test_changed_roster_cancels_pending_job(self):
        c = self.c
        i = jobs.submit(c, MID, vod=12345678)["id"]
        with write(c):
            c.execute("UPDATE player_matches SET username='test edit' WHERE match_id=? AND vpg_user_id=?",
                      (MID,UID))
        with worker_lock(self.db) as owner:
            self.assertIsNone(jobs.claim(c,owner,selected=i))
        self.assertEqual(c.execute("SELECT state FROM studio_video_jobs WHERE id=?", (i,)).fetchone()[0],
                         "CANCELLED")
