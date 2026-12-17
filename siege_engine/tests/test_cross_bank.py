import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np

from siege_engine.tracking.revision import fingerprints
from siege_engine.vision.cross_bank import CrossBank
from siege_engine.vision.observations import Observations


class CrossClockTests(unittest.TestCase):
    def setUp(self):
        self.obs = Observations.empty(44,12,(1,90000))
        self.obs.pts[:] = np.arange(60)*3000
        self.obs.live[:] = True
        self.alignment = SimpleNamespace(valid=np.ones(12,bool),lift=np.zeros(12,np.int16))
        self.bank = CrossBank(12)
        self.groups = np.zeros((2,30,6,6),np.uint8)
        self.groups[:,:,0] = [9,40,101,93,76,108]
        self.groups[1,:,0,0] = 100+np.arange(30)
        self.bank.add(0,self.groups)
        self.bank.add(6,self.groups[1:])

    def test_selects_final_terrain_and_preserves_every_subframe(self):
        self.bank.finish(self.obs,True,self.alignment)
        np.testing.assert_array_equal(self.obs.cross_ball[:,0,0],np.tile(100+np.arange(30),2))
        self.assertEqual(self.obs.meta["cross_usable_frames"],60)
        with tempfile.TemporaryDirectory() as d:
            filename = Path(d)/"measurements.npz"
            self.obs.save(filename)
            recovered = Observations.load(filename)
            np.testing.assert_array_equal(recovered.cross_ball,self.obs.cross_ball)
            self.assertEqual(fingerprints(recovered),fingerprints(self.obs))
            recovered.cross_ball[24,0,4] += 1
            changed = np.frombuffer(fingerprints(recovered),dtype="V12") != np.frombuffer(fingerprints(self.obs),dtype="V12")
            self.assertEqual(np.flatnonzero(changed).tolist(),[4])

    def test_uses_final_interstitial_mask_and_individual_pts(self):
        self.obs.live[2] = False
        self.obs.pts[27] = np.iinfo(np.int64).min
        self.alignment.lift[7] = 60
        self.alignment.valid[10] = False
        self.bank.finish(self.obs,False,self.alignment)
        valid = np.r_[np.arange(10),np.arange(15,27),28,29]
        np.testing.assert_array_equal(np.flatnonzero(self.obs.cross_ball[:,0,0]),valid)
        self.assertTrue((self.obs.cross_ball[valid,0,0] == 9).all())
        self.obs._check_cross()

    def test_rejects_malformed_and_unclocked_input_before_opening_file(self):
        self.bank.finish(self.obs,False,self.alignment)
        a = self.obs.cross_ball
        cases = [a[:-1],a.astype(np.float32)]
        for col,x in [(0,8),(0,215),(1,3),(1,124),(2,0)]:
            v = a.copy()
            v[11,0,col] = x
            cases.append(v)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"invalid.npz"
            for value in cases:
                self.obs.cross_ball = value
                with self.assertRaises(ValueError):
                    self.obs.save(p)
                self.assertFalse(p.exists())
            self.obs.cross_ball = a
            self.obs.pts[7] = np.iinfo(np.int64).min
            with self.assertRaises(ValueError):
                self.obs.save(p)
            self.assertFalse(p.exists())

    def test_legacy_replay_has_no_crosses(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"original.npz"
            self.obs.save(p)
            loaded = Observations.load(p)
            self.assertIsNone(loaded.cross_ball)
            self.assertEqual(fingerprints(loaded),fingerprints(self.obs))
