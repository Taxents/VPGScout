"""Fault-inject the playback-only publisher on an isolated copy of the real ledger."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from siege_ai_v2.queue_lease import worker_lock
from siege_engine import replay
from siege_engine.export import standalone
from siege_engine.release import duplicate
from siege_engine.store import connect, install, version, write
from siege_engine.tracking.timeline import ESTIMATE, LIVE, RADAR, REFERENCE, Timeline, checksum
from .test_recovery import MID, state


def track():
    x = Timeline.empty(MID, np.arange(60)*15_000, (1, 90_000))
    x.flags[:] = LIVE
    x.xy[:] = [52.5, 33.]
    x.xy[:,:,0] += np.arange(23)
    x.source[:] = RADAR
    x.source[4:8, 8] = REFERENCE
    return x


def repaired(x, *args, **kw):
    y = copy.deepcopy(x)
    y.source[4:8, 8] = ESTIMATE
    y.disputes[4:8] |= 1 << 8
    return y


class AnonymousTests(unittest.TestCase):
    def test_repair_cannot_move_a_measurement_or_create_a_direct_observation(self):
        x = track()
        y = repaired(x)
        self.assertEqual(replay.validate_pair(x, y)["supported"], 60)
        for k, idx, value in (("xy", (4,3,1), 33.25), ("pts", 4, 60106), ("source", (4,8), RADAR),
                              ("disputes", 4, 0), ("z", 10, 4.0)):
            bad = copy.deepcopy(y)
            getattr(bad,k)[idx] = value
            with self.assertRaises(ValueError):
                replay.validate_pair(x, bad)


@unittest.skipUnless(os.environ.get("SIEGE_TEST_LIBRARY"), "requires a migrated fixture library")
class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="studio-playback-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.db = self.root / "test.sqlite"
        duplicate(Path(os.environ["SIEGE_TEST_LIBRARY"]), self.db)
        self.c = connect(self.db)
        self.addCleanup(self.c.close)
        install(self.c)
        self.rev = self.c.execute("SELECT revision_sha FROM video_active WHERE match_id=?", (MID,)).fetchone()[0]
        self.base = self.root / "timelines" / str(MID) / (self.rev + ".npz")
        self.sha = track().save(self.base)
        source = self.root / "receipt"
        source.write_bytes(b'{"fixture":1658000}')
        revision = checksum(source)
        bundle = self.root / "scouting-reconstructions" / str(MID) / revision
        bundle.mkdir(parents=True)
        self.receipt = bundle / "timeline.json"
        source.rename(self.receipt)
        with write(self.c):
            self.c.execute("DELETE FROM video_replays WHERE match_id=?", (MID,))
            self.c.execute("UPDATE match_video_runs SET timeline_sha=?, source_revision=? WHERE revision_sha=?",
                           (self.sha, revision, self.rev))

    def publish(self, solve=repaired, **options):
        with worker_lock(self.db) as permit:
            self.assertTrue(permit)
            with (patch.object(replay, "measurements", return_value=(None, None)),
                  patch.object(replay, "reconstruct", side_effect=solve)):
                return replay.next_replay(self.c, self.db, pulse=lambda:None, mid=MID, **options)

    def test_cached_replay_can_fail_without_touching_credits_or_export(self):
        before, generation = state(self.c), version(self.c)
        original = standalone(self.c, self.root, MID, self.rev)
        self.assertEqual(self.publish()["added"], 4)
        self.assertEqual(version(self.c), generation+1)
        self.assertIsNone(self.publish())
        rel, sha = replay.lookup(self.c,MID,self.rev,self.sha)
        self.assertEqual(Timeline.load(self.root/rel,sha).summary()["direct"], 56)
        self.assertNotEqual(standalone(self.c,self.root,MID,self.rev)["sha256"], original["sha256"])
        self.assertEqual(self.publish(force=True)["state"], "ready")
        self.assertEqual(version(self.c), generation+1)
        self.receipt.write_bytes(b"changed")
        self.assertEqual(self.publish(force=True)["state"], "retained")
        self.assertIsNone(self.publish())
        self.assertEqual(replay.lookup(self.c,MID,self.rev,self.sha), (rel,sha))
        (self.root/rel).write_bytes(b"corrupt")
        self.assertEqual(standalone(self.c,self.root,MID,self.rev)["sha256"], original["sha256"])
        self.assertEqual(state(self.c), before)

    def test_missing_source_backs_off_then_recovers(self):
        receipt = self.receipt.read_bytes()
        self.receipt.write_bytes(b"changed")
        self.assertEqual(self.publish()["state"], "unavailable")
        self.assertIsNone(self.publish())
        self.receipt.write_bytes(receipt)
        with write(self.c):
            self.c.execute("UPDATE studio_media_retries SET retry_utc=0")
        self.assertEqual(self.publish()["state"], "ready")
        self.assertIsNone(self.c.execute("SELECT 1 FROM studio_media_retries WHERE kind='replay'").fetchone())

    def test_changed_revision_during_solve_cannot_publish(self):
        def replace(base, *args, **kwargs):
            with write(self.c):
                self.c.execute("UPDATE match_video_runs SET source_revision=? WHERE revision_sha=?",
                               ("0"*64, self.rev))
            return repaired(base)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.publish(solve=replace)
        self.assertIsNone(replay.lookup(self.c,MID,self.rev,self.sha))

    def test_unavailable_base_is_bounded_and_interruption_is_immediate(self):
        with self.assertRaises(InterruptedError):
            self.publish(solve=InterruptedError())
        self.assertIsNone(replay.lookup(self.c,MID,self.rev,self.sha))
        self.base.write_bytes(b"bad")
        self.assertEqual(self.publish()["state"], "deferred")
        self.assertIsNone(self.publish())
