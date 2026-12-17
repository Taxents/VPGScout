"""Reproduce the layout, detector handover and anonymous-assignment regressions."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.tracking import field
from siege_engine.tracking.timeline import Timeline,LIVE
from siege_engine.tracking.revision import fingerprints
from siege_engine.vision.fusion import Layout,fuse
from siege_engine.vision.observations import Observations


def hud(n=48, players=11):
    r=np.zeros((n,48,5),np.uint8)
    for i in range(2*players):
        r[:,i,0]=23+i%players*12
        r[:,i,1]=28+(i//players)*70
        r[:,i,2+i//players]=245
    return r


class Evidence(unittest.TestCase):
    def test_a_warp_cannot_win_by_marker_count(self):
        for tilt,expect in ((False,"discs"),(True,"tilted")):
            probe=Layout("auto")
            rows=dict(discs=hud(players=9),triangles=hud(players=5),
                      white=hud(players=8),tilted=hud())
            single={True:hud(players=1),False:hud(players=4)}
            edges=np.full(48,55 if tilt else 1)
            probe.observe(np.arange(48),rows,single,edges)
            result=np.zeros_like(rows["discs"])
            classic=result.copy()
            probe.apply(result,classic)
            self.assertEqual(expect,probe.chosen)
            np.testing.assert_array_equal(result,rows[expect])
            np.testing.assert_array_equal(classic,single[tilt])

    def test_noisy_colour_reader_cannot_flood_the_pitch(self):
        k=hud()
        k[:,:,1]//=2
        y=hud(players=5)
        out=fuse(k,y)
        self.assertTrue(((out[:,:,2:4]>138).sum((1,2))==10).all())
        k[:]=y
        k[:,14]=[45,44,0,0,222]
        y[:,14]=[46,45,0,0,241]
        joined=fuse(k,y)
        self.assertTrue(((joined[:,:,4]>130).sum(1)==1).all())

    def test_controller_evidence_is_part_of_the_replay_identity(self):
        before=Observations.empty(9,8,(1,30))
        before.markers=np.zeros_like(before.bodies)
        before.markers[3,2]=[155,90,4,.9,180,210,44]
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"source.npz"
            before.save(p)
            after=Observations.load(p)
            self.assertEqual(fingerprints(before),fingerprints(after))
            after.markers[3,2,2]=1
            self.assertNotEqual(fingerprints(before),fingerprints(after))
            self.assertEqual(fingerprints(before)[:36],fingerprints(after)[:36])

    def test_dark_model_switch_keeps_batch_and_prior_centres(self):
        import torch
        from siege_engine.vision.extractor import Extractor
        reader=Extractor(backend="cpu",check=lambda:None)
        reader.ball_scores={"motion":0,"dark":0}
        reader.dark=reader.decided=False
        reader.probes=0
        reader.alternates=[]
        def peaks(rgb,centre,valid,dark):
            result=torch.zeros(len(centre),5,8,3)
            result[:,:,0,:]=torch.tensor([244.,255.,.92 if dark else .28])
            return result.masked_fill(~valid[:,:,None,None],0)
        data=np.zeros((371*5,8,3),np.float32)
        with patch.object(reader,"_exposures",side_effect=peaks):
            for t in range(0,371,7):
                group=np.arange(t,min(371,t+7))
                visible=torch.ones((len(group),5),dtype=torch.bool)
                visible[0,0]=False
                reader._ball(None,group,visible,visible,group,data)
        self.assertTrue(reader.dark)
        self.assertEqual(reader.alternates,[])
        np.testing.assert_allclose(data[2::5,0,2],.92,atol=.001)
        self.assertFalse(data[::35].any())

    def test_competing_crops_are_never_two_votes(self):
        from siege_engine.vision.name_reader import coalesce
        a=dict(tick=40,x=200,y=95,q=.91,kind="handle",uid=100)
        b=dict(a,kind="shirt",x=201,q=.94,marker=4)
        one=coalesce([a,b])
        self.assertEqual(len(one),1)
        self.assertEqual((one[0]["marker"],one[0]["kind"]),(4,"handle"))
        self.assertTrue(coalesce([a,dict(b,uid=199)])[0]["conflict"])

    def test_flow_cannot_create_a_second_keeper(self):
        if field.native() is None:
            self.skipTest("build the native solver to run its Python adapter tests")
        n=100
        x=Timeline.empty(9,np.arange(n),(1,6))
        x.flags[:]=LIVE
        rows=[]
        for t in range(n):
            detections=np.array([[4.+8*j,34.,.98,1.,-1.] for j in range(11)
                                 if not (j==3 and 20<=t<=38)])
            rows.append((np.roll(detections,t,axis=0),[]))
        field.assign(x,0,rows,0)
        self.assertEqual(int(x.direct[:,0].sum()),100)
        self.assertFalse(x.direct[20:39,3].any())
        self.assertTrue(x.disputes[39] & (1<<3))
        self.assertTrue(np.all(x.xy[:,0,0]==4))
        self.assertEqual(x.summary()["player_jumps"],0)
        self.assertGreater(int(x.direct.sum()),1070)
