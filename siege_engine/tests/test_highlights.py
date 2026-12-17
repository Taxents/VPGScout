"""Verify media selection, file ownership and retry rules on a private ledger copy."""
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from siege_engine.media import clips
from siege_engine.release import duplicate
from siege_engine.store import connect, install, write
from siege_engine.tracking.timeline import checksum


@contextmanager
def local_range(*args):
    yield None, 0


def fake_encode(media, offset, target, **kw):
    target.write_bytes(b"synthetic clip")
    return checksum(target), target.stat().st_size


@unittest.skipUnless(os.environ.get("SIEGE_TEST_LIBRARY"), "requires a migrated fixture library")
class ClipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="studio-highlight-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        db = self.root / "library.sqlite"
        duplicate(Path(os.environ["SIEGE_TEST_LIBRARY"]), db)
        self.c = connect(db)
        self.addCleanup(self.c.close)
        install(self.c)
        self.uid, self.event = self.c.execute("""SELECT vpg_user_id,event_id FROM player_highlights
            WHERE match_id=1654168 AND vpg_user_id=945119""").fetchone()
        self.path = self.root / "highlights" / str(self.uid) / (self.event + ".mp4")
        with write(self.c):
            self.c.execute("DELETE FROM studio_media_retries")

    def render(self, encode=fake_encode):
        with patch.object(clips,"_range",local_range), patch.object(clips,"encode",side_effect=encode):
            return clips.materialize(self.c,self.root,only=1654168,recover=True)

    def test_missing_clip_recovers_and_unknown_files_survive(self):
        self.assertTrue(self.render()[0]["ready"])
        self.assertEqual(self.path.read_bytes(),b"synthetic clip")
        self.assertEqual(self.render(),[])
        self.path.write_bytes(b"an unrelated recording")
        self.assertFalse(self.render()[0]["ready"])
        self.assertEqual(self.path.read_bytes(),b"an unrelated recording")
        self.assertEqual(self.render(),[])
        self.assertIsNone(self.c.execute("SELECT local_mp4_path FROM player_highlights WHERE event_id=?",
                                        (self.event,)).fetchone()[0])

    def test_interruption_and_withdrawal_win_the_race(self):
        def interrupt(*args,**kw):
            raise InterruptedError()
        with self.assertRaises(InterruptedError):
            self.render(interrupt)
        self.assertFalse(self.path.exists())
        def withdraw(*args,**kw):
            with write(self.c):
                self.c.execute("UPDATE video_credits SET withheld=1 WHERE event_id=? AND vpg_user_id=?",
                               (self.event,self.uid))
            return fake_encode(*args,**kw)
        self.assertFalse(self.render(withdraw)[0]["ready"])
        self.assertFalse(self.path.exists())

    def test_missing_clip_backoff_does_not_repeat_requests(self):
        def unavailable(*args,**kw):
            raise FileNotFoundError()
        self.assertFalse(self.render(unavailable)[0]["ready"])
        self.assertEqual(self.render(),[])
        with write(self.c):
            self.c.execute("UPDATE studio_media_retries SET retry_utc=0")
        self.assertTrue(self.render()[0]["ready"])

    def test_only_displaced_owned_clips_can_be_evicted(self):
        self.assertTrue(self.render()[0]["ready"])
        with write(self.c):
            for i in range(5):
                key=f"{i:032x}"
                self.c.execute("""INSERT INTO video_events SELECT ?,match_id,revision_sha,tick_start,tick_end,
                  source_us,clock_sec,side,event_type,outcome,reason,data_json FROM video_events
                  WHERE event_id=?""",(key,self.event))
                self.c.execute("""INSERT INTO video_credits SELECT ?,vpg_user_id,duty,slot,evidence_tier,
                  confidence,cue_tick,cue,proof_json,withheld FROM video_credits WHERE event_id=?
                  AND duty='actor' AND vpg_user_id=?""",(key,self.event,self.uid))
                path=self.path.with_name(key+".mp4")
                sha,n=fake_encode(None,0,path)
                self.c.execute("INSERT INTO video_clip_cache VALUES(?,?,?,?,?)",
                    (key,path.relative_to(self.root).as_posix(),sha,n,"2026-12-0"+str(i+1)))
        clips._trim(self.c,self.root,self.uid,lambda:None)
        self.assertTrue(self.path.exists())
        self.assertEqual(len(list(self.path.parent.glob("*.mp4"))),3)
        self.assertEqual(self.c.execute("SELECT count(*) FROM video_clip_cache").fetchone()[0],3)
