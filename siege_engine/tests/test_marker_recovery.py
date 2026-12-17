"""Faint HUD evidence stays independent from original sightings and identity."""
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.vision import marker_recovery as marker


def scene(kind=3, n=17):
    """Four contemporaneous stable marks and a distinct moving candidate."""
    radar = np.zeros((n,48,5),np.uint8)
    peaks = np.zeros_like(radar)
    live = np.ones(n,bool)
    cuts = np.zeros(n,bool)
    cuts[0] = True
    column = 2+int(kind>=3)
    for k,(x,y) in enumerate(((26,40),(57,88),(127,93),(167,30))):
        radar[:,k,:2] = [x,y]
        radar[:,k,column] = 224
        peaks[:,k] = [x,y,kind,241,0]
    peaks[:,4] = [70,39,kind,238,1]
    peaks[:,4,0] += np.arange(n,dtype=np.uint8)
    for i in [3,n-4]:
        radar[i,4,:2] = peaks[i,4,:2]
        radar[i,4,column] = 205
    return radar,peaks,live,cuts


class MarkerRecoveryTests(unittest.TestCase):
    def test_strong_measured_rows_do_not_modify_the_source(self):
        for kind in (1,2,3,4):
            with self.subTest(kind=kind):
                inputs = scene(kind)
                prior = [a.copy() for a in inputs]
                out,report = marker.recover(*inputs)
                for a,b in zip(inputs,prior,strict=True):
                    np.testing.assert_array_equal(a,b)
                self.assertEqual(out.shape,(17,16,4))
                self.assertEqual(out.dtype,np.uint8)
                self.assertEqual(out[8,0,:3].tolist(),[78,39,int(kind>=3)])
                self.assertEqual(report["placed"],int((out[:,:,3]>0).sum()))
                self.assertTrue(report["anchors"]>0)
                self.assertTrue((out[:,:,3]<=165).all())
                self.assertFalse(out[[0,3,-4,-1]].any())
                self.assertFalse(out[:,1:].any())

    def test_other_team_ball_existing_player_and_unsynchronised_frames(self):
        for case in ("opponent","ball","seen","clock","cut","missing","fork","ambiguous","blank"):
            with self.subTest(case=case):
                r,p,live,cuts = scene()
                if case=="opponent": r[8,4] = [80,39,64,0,0]
                if case=="ball": r[8,4] = [78,40,0,0,85]
                if case=="seen": r[8,4] = [79,38,0,128,0]
                if case=="clock": r[8,:4] = 0
                if case=="cut": cuts[8] = True
                if case=="missing": live[8] = False
                if case=="fork": p[7,5] = [80,39,3,241,0]
                if case=="ambiguous": p[8,4,4] = 78
                if case=="blank": p[8,4] = 0
                out,_ = marker.recover(r,p,live,cuts)
                self.assertFalse(out[8].any())

    def test_one_location_or_wrong_class_cannot_calibrate(self):
        for case in ("one","wrong","few","interstitial","unbracketed"):
            with self.subTest(case=case):
                r,p,live,cuts = scene(1)
                if case=="one":
                    r[:,:4,:2] = [29,49]
                    p[:,:4,:2] = [29,49]
                if case=="wrong":
                    r[:,:,3] = r[:,:,2]
                    r[:,:,2] = 0
                if case=="few":
                    r[:7] = 0
                    r[10:] = 0
                if case=="interstitial":
                    live[6] = False
                if case=="unbracketed":
                    r[:,4] = 0
                out,_ = marker.recover(r,p,live,cuts)
                self.assertFalse(out[8].any())

    def test_does_not_count_a_stationary_pitch_junction(self):
        r,p,live,cuts = scene()
        p[:,4,:2] = [45,57]
        r[:,4] = 0
        out,_ = marker.recover(r,p,live,cuts)
        self.assertFalse(out.any())

    def test_movement_does_not_break_through_a_fully_measured_side(self):
        r,p,live,cuts = scene()
        r[8,5:12,3] = 212
        r[8,5:12,0] = np.arange(120,190,10)
        r[8,5:12,1] = 80
        out,_ = marker.recover(r,p,live,cuts)
        self.assertFalse(out[8].any())

    def test_bounded_blocks_are_equivalent_across_the_seam(self):
        inputs = scene()
        prior,report = marker.recover(*inputs)
        extended = [np.concatenate([a]*63) for a in inputs]
        out,whole = marker.recover(*extended)
        np.testing.assert_array_equal(out,np.concatenate([prior]*63))
        self.assertEqual(whole["placed"],63*report["placed"])

    def test_empty_and_mismatched_captures(self):
        r,p,live,cuts = scene()
        out,report = marker.recover(r[:0],p[:0],live[:0],cuts[:0])
        self.assertEqual(out.shape,(0,16,4))
        self.assertEqual(report["placed"],0)
        for args in ((r,p[:-1],live,cuts),(r,p,live.astype(int),cuts),
                     (r,p.astype(float),live,cuts)):
            with self.assertRaises(ValueError):
                marker.recover(*args)

    def test_local_classifier_is_frozen_and_numeric(self):
        import torch
        old = torch.get_num_threads()
        self.addCleanup(torch.set_num_threads,old)
        torch.set_num_threads(1)
        tile = torch.empty((2,128,224,3),dtype=torch.uint8)
        tile[:] = torch.tensor([42,118,84],dtype=torch.uint8)
        y,x = torch.meshgrid(torch.arange(-5,6),torch.arange(-5,6),indexing="ij")
        radius = ((x+.4)**2+(y+.4)**2).sqrt()
        patch = tile[0,60:71,30:41]
        patch[radius<3.6] = torch.tensor([206,214,199],dtype=torch.uint8)
        patch[radius<2.6] = torch.tensor([145,25,18],dtype=torch.uint8)
        saved = tile.clone()
        rows = marker.propose(tile)
        self.assertEqual(rows.dtype,torch.uint8)
        self.assertEqual(tuple(rows.shape),(2,48,5))
        self.assertTrue(torch.equal(tile,saved))
        self.assertFalse(rows[1].any())
        self.assertTrue((((rows[0,:,:2].float()-torch.tensor([35,65]))**2).sum(1)<=4).any())
        with self.assertRaises(ValueError):
            marker.propose(tile.float())
        with self.assertRaises(ValueError):
            marker.propose(tile[:,:,:200])

    def test_wrong_weight_manifest_is_refused(self):
        with patch.object(marker.Path,"read_bytes",return_value=b'{"schema":999}'):
            with self.assertRaises(ValueError):
                marker._weights.__wrapped__()


if __name__=="__main__":
    unittest.main()
