import unittest

import numpy as np

from siege_engine.vision.glyphs import propose, recover, templates


def fixture(n=9,side=0):
    readings=np.zeros((n,48,5),np.uint8)
    extra=np.zeros_like(readings)
    extra[:,24*side]=[24,64,185,52,146 if side else 128]
    extra[:,24*side,0]+=np.arange(n,dtype=np.uint8)
    readings[0,0,:2]=extra[0,24*side,:2]
    readings[-1,0,:2]=extra[-1,24*side,:2]
    readings[[0,-1],0,2+side]=207
    live=np.ones(n,bool)
    cut=np.zeros(n,bool)
    cut[0]=True
    return readings,extra,live,cut


class GlyphTests(unittest.TestCase):
    def test_paired_anchors_supply_low_confidence_only(self):
        for side in range(2):
            radar,extra,live,cut=fixture(side=side)
            before=radar.copy()
            rows,stats=recover(radar,extra,live,cut)
            np.testing.assert_array_equal(before,radar)
            self.assertEqual(stats[side],dict(anchors=2,eligible=7,placed=7))
            self.assertEqual(stats[1-side]["placed"],0)
            self.assertTrue(((rows[1:-1,0,2+side]>=128)&(rows[1:-1,0,2+side]<=160)).all())
            np.testing.assert_array_equal(rows[:,0,:2],extra[:,24*side,:2])
            np.testing.assert_array_equal(rows[:,:,4],radar[:,:,4])
            again,counts=recover(rows,extra,live,cut)
            np.testing.assert_array_equal(again,rows)
            self.assertEqual(counts[side]["placed"],0)

    def test_conflicts_missing_flanks_and_crossings_fail_closed(self):
        for case in ("cut","missing","gap","fork","long","ball","opponent","weak","line","blue"):
            with self.subTest(case=case):
                radar,extra,live,cut=fixture(n=19 if case=="long" else 9,side=int(case=="blue"))
                if case=="cut":cut[4]=True
                if case=="missing":live[4]=False
                if case=="gap":extra[4]=0
                if case=="fork":extra[4,1]=[29,66,210,72,131]
                if case=="ball":radar[4,1]=[27,64,0,0,180]
                if case=="opponent":radar[4,1]=[30,65,0,242,0]
                if case=="weak":radar[-1,0,2]=153
                if case=="line":extra[4,0,:2]=[28,84]
                if case=="blue":extra[4,24,4]=127
                recovered,_=recover(radar,extra,live,cut)
                np.testing.assert_array_equal(recovered,radar)

    def test_no_replacement_of_existing_evidence_or_overfull_squad(self):
        radar,extra,live,cut=fixture()
        radar[2,1]=[26,63,109,0,13]
        radar[3,:11,2]=209
        radar[3,:11,0]=125
        radar[4,:,4]=18
        radar[5,0]=[29,64,154,0,119]
        result,_=recover(radar,extra,live,cut)
        np.testing.assert_array_equal(result[:,:,4],radar[:,:,4])
        np.testing.assert_array_equal(result[3:6],radar[3:6])
        radar[5,0]=0
        result,_=recover(radar,extra,live,cut)
        self.assertGreater(result[2,1,2],127)
        self.assertEqual(int(result[2,1,1]),63)
        np.testing.assert_array_equal(result[3:5],radar[3:5])

    def test_numeric_glyph_reader(self):
        import torch
        old=torch.get_num_threads()
        self.addCleanup(torch.set_num_threads,old)
        torch.set_num_threads(1)
        a=np.full((2,128,224,3),97.,np.float32)
        masks,colour=templates()
        a[0,60:71,30:41]+=masks[0,:,:,None]*60
        a[0,20:31,150:161]+=masks[1,:,:,None]*100
        a[0,20:31,150:161,0]+=colour*160
        peaks=propose(torch.from_numpy(a)).numpy()
        self.assertEqual(peaks.shape,(2,48,5))
        self.assertFalse(peaks[1].any())
        self.assertEqual(peaks[0,0,:2].tolist(),[36,65])
        self.assertEqual(peaks[0,24,:2].tolist(),[156,25])
        self.assertGreater(peaks[0,24,4],133)
