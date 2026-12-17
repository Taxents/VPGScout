"""An aim symbol cannot move between exposures, cameras or halves."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.media.halves import assemble, _part
from siege_engine.tracking.revision import fingerprints
from siege_engine.vision.observations import Observations


def recording(origin=91, den=30, x=320, seal=True):
    o=Observations.empty(42,6,[1,den],origin_pts=origin,end_pts=origin+den,
                         clock="presentation",layout="circle")
    o.live[:]=True
    o.pts[:]=origin+np.arange(30)*(den//30)
    o.meta["landing_marks"]={"reader":"pitch-cross-v1"}
    o.landing_marks=np.zeros((6,3,3),np.float32)
    o.landing_marks[3,0]=[x,431,.92]
    if seal:
        o.seal_landing()
    return o


class LandingBindingTests(unittest.TestCase):
    def test_roundtrip_and_local_input_history(self):
        one=recording()
        two=recording(x=321)
        before=np.frombuffer(fingerprints(one),dtype="V12")
        after=np.frombuffer(fingerprints(two),dtype="V12")
        np.testing.assert_array_equal(np.flatnonzero(before!=after),[3])
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"test.npz"
            one.save(path)
            new=Observations.load(path)
        self.assertEqual(new.meta,one.meta)
        np.testing.assert_array_equal(new.landing_marks,one.landing_marks)
        self.assertFalse(new.ball.any())
        with self.assertRaises(ValueError):
            new.seal_landing()

    def test_raw_dependencies_cannot_be_substituted(self):
        original=recording()
        for key in ("bodies","pts","live","cut","ball","landing_marks"):
            with self.subTest(key=key):
                o=deepcopy(original)
                a=getattr(o,key)
                a.flat[0]=not a.flat[0] if a.dtype==np.bool_ else a.flat[0]+1
                with self.assertRaises(ValueError):
                    o._check_landing()
        for key in ("layout","match_id","origin_pts","end_pts","timebase","clock","landing_marks"):
            o=deepcopy(original)
            del o.meta[key]
            with self.assertRaises(ValueError):
                o._check_landing()
        o=deepcopy(original)
        o.landing_marks=None
        with self.assertRaises(ValueError):
            o._check_landing()
        del o.meta["landing_marks"]
        o._check_landing()

    def test_unclocked_or_invalid(self):
        for x,y,q in ((960,90,.5),(-1,15,.9),(50,540,.9),(50,250,np.nan),(20,10,1.1),(20,10,0)):
            o=recording(seal=False)
            o.landing_marks[3,0]=[x,y,q]
            with self.assertRaises(ValueError):
                o.seal_landing()
        for field in ("live","pts"):
            o=recording(seal=False)
            if field=="live":
                o.live[3]=False
            else:
                o.pts[17]=np.iinfo(np.int64).min
            with self.assertRaises(ValueError):
                o.seal_landing()

    def test_two_clock_round_trip_and_changed_half(self):
        a,b=recording(),recording(origin=211,den=90000,x=420)
        pair=[("1"*64,a),("2"*64,b)]
        ctx=dict(mid=42,score=[0,0])
        o=assemble(pair,ctx)
        o._check_landing()
        self.assertTrue(o.cut[6])
        for p,(_,original) in zip(o.meta["segments"],pair):
            sub=_part(o,p)
            np.testing.assert_array_equal(sub.cut,original.cut)
            np.testing.assert_array_equal(sub.landing_marks,original.landing_marks)
        self.assertTrue(o.cut[6])
        o.meta["segments"][1]["source"]="3"*64
        with self.assertRaises(ValueError):
            o._check_landing()
        b.landing_marks=None
        del b.meta["landing_marks"]
        with self.assertRaisesRegex(ValueError,"landing_marks"):
            assemble(pair,ctx)

    def test_reader_packs_after_arrow_mask_without_replacing_bodies(self):
        import torch
        from siege_engine.vision import extractor
        from siege_engine.vision.readout import Readout
        from .test_ball_landing_marks import exposure, stamp
        frame=exposure()
        stamp(frame,"plus")
        rgb=torch.from_numpy(frame[None])
        bodies=torch.zeros(1,32,7)
        markers=torch.zeros_like(bodies)
        blocked=torch.zeros((1,32),dtype=torch.bool)
        blocked[0,2]=True
        with patch.object(extractor.ops,"bodies",return_value=(bodies,rgb)), \
                patch.object(extractor.indicators,"detect",return_value=markers), \
                patch("siege_engine.vision.edge_arrows.mask",return_value=blocked):
            args=extractor._measure_bodies(None,rgb,arrows=True,landings=True)
            plain=extractor._measure_bodies(None,rgb)
        self.assertEqual(len(plain),2)
        players,labels,mask,reticle=Readout(None,*args).arrays()
        np.testing.assert_array_equal(mask,blocked.numpy())
        np.testing.assert_array_equal(players,plain[0].numpy())
        np.testing.assert_array_equal(labels,plain[1].numpy())
        self.assertGreater(reticle[0,0,2],.86)
