"""Fixture holdouts and repeated physical teacher words."""
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np

from siege_engine.vision.ocr_data import Shard
from siege_engine.vision.ocr_teacher import selected, confirmed_training


def fixture(mid, n=4):
    return Shard(str(mid),str(mid),dict(mid=mid,version=1,vod=str(mid),source_sha=str(mid),roster_sha="roster"),
                 np.zeros((n,32,192,3),np.uint8),np.full((n,3),"ALPHA",dtype="U8"),
                 np.full((n,3),.93,np.float32),tuple(f"{mid}.{i}" for i in range(n)),
                 np.ones(n,np.uint8),np.arange(n)*2)


class TeacherTests(TestCase):
    def setUp(self):
        self.s = fixture(7)
        self.table = {"ALPHA":12, "ALPHE":13}

    def picks(self):
        return list(selected(self.s,self.table))

    def test_solo_evaluation_must_apply_the_same_word_gates_as_video(self):
        from siege_engine.vision.ocr_eval import _admitted
        positions=[(0,0,0,kind,0) for kind in ("badge","caption","badge","platform")]
        words=[("ALPHA",.91),("ALPHA",.91),("ALPHE",.91),("ALPHE",.95)]
        raw=[(12,.91),(12,.91),(13,.91),(13,.95)]
        self.assertEqual(_admitted(positions,self.table,{"ALPHA"},words,raw),
                         [raw[0],None,None,raw[3]])

    def test_exact_teacher_is_observed_never_completed_from_the_roster(self):
        self.assertEqual(self.picks(),[(i,"ALPHA") for i in range(4)])
        self.s.names[:,:2] = "ALPH"
        self.assertEqual(self.picks(),[])

    def test_conflicting_third_view_or_unreliable_word(self):
        self.s.names[1,2] = "ALPHE"
        self.assertEqual([i for i,_ in self.picks()],[0,2,3])
        self.s.confidence[0] = .68
        self.assertFalse(self.picks())

    def test_neither_camera_boxes_nor_duplicate_images_count_twice(self):
        self.s.ticks[:] = [2,2,2,8]
        self.assertFalse(self.picks())
        self.s.ticks[:] = [2,4,6,8]
        self.s.ids = ("first","first","first","last")
        self.assertFalse(self.picks())

    def test_require_a_separate_time_and_same_type_of_exposure(self):
        self.s.styles[:2] = 3
        self.assertFalse(self.picks())
        self.s.styles[:] = 1
        self.s.ticks[:] = [0,1,2,3]
        self.assertFalse(self.picks())
        self.s.ticks = None
        with self.assertRaises(ValueError):
            self.picks()

    def test_sampling_cap_covers_the_range_without_duplicating_frames(self):
        shard = fixture(7,80)
        hits = list(selected(shard,self.table,cap=6))
        self.assertEqual((len(hits),hits[0][0],hits[-1][0]),(6,0,79))
        self.assertEqual(len(set(hits)),len(hits))

    def test_unseen_fixtures_are_never_queried_and_withheld_accounts_are_not_targets(self):
        held = [fixture(1654178),fixture(1664557)]
        db = SimpleNamespace(close=lambda:None, execute=lambda *a:[])
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"test"
            path.write_bytes(b"fixture database")
            with (patch("siege_engine.store.connect",return_value=db),
                  patch("siege_engine.store.context",return_value={"sha":"roster","mid":7}) as ctx,
                  patch("siege_engine.vision.name_reader.aliases",return_value=(self.table,set()))):
                rows, proof = confirmed_training([self.s,*held],path)
                ctx.assert_called_once_with(db,7)
                self.assertEqual(len(rows),4)
                self.assertEqual(proof["selected"],4)
                db.execute=lambda *a:[(12,)]
                with self.assertRaisesRegex(ValueError,"no valid"):
                    confirmed_training([self.s,*held],path)
                self.s.meta["roster_sha"] = "changed"
                with self.assertRaisesRegex(ValueError,"roster"):
                    confirmed_training([self.s,*held],path)
