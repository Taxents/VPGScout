"""An original source and a fresh receipt must prove one physical clock."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import tempfile
import json
import unittest

import numpy as np

from siege_engine.validation import recapture
from siege_engine.validation.exposure_match import aligned, localize, phase
from siege_engine.scouting.archive_exposure import _digest, _roster
from siege_engine.vision.ocr_corpus import Capture, sha
from siege_engine.vision.observations import Observations


class CaptureTests(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.root = Path(cache.name)
        teams = ("A","B")
        self.ctx = dict(teams=teams,mid=7,sha="a"*64,roster=[
            (t+1,"P"+str(t),teams[t//11],"team","CB",t%11,"442") for t in range(22)])
        src = dict(fixture=7,vod="120",start=80,fps=6,count=24)
        self.spec = dict(**src,duration=4,source_sha=_digest(src),manifest_sha="e"*64,
                         lineup_sha=_digest(_roster(self.ctx)))
        self.manifest = self.root/"manifest.json"
        self.manifest.write_text(json.dumps([self.spec]))
        self.index = sha(self.manifest)
        self.observed = Observations.empty(7,24,(1,30),clock="presentation",origin_pts=2400,
                            end_pts=2520,start_us=80_000_000,vod="120",board=dict(qualified=True),
                            ocr_crops=1,ocr_reads=0,live_ticks=24,missing_pts=0,width=1280,height=720,
                            layout="discs",radar_reader="discs")
        self.observed.pts[:] = 2400+np.arange(120)
        self.observed.live[:] = True
        self.path = self.root/"7-0000000000.npz"
        self.observed.save(self.path)
        self.folder = self.root/"ocr-0000000000"
        self.capture = Capture(self.folder,mid=7,vod="120",start_us=80_000_000,
                               source_sha="c"*64,roster_sha=self.ctx["sha"])
        self.capture.record([(6,404,211,"badge",1)],[np.full((24,80,3),17,np.uint8)],
                            [[("MOON_21",.95)]*3])
        ocr = self.capture.finish(self.observed)
        self.meta = dict(spec=self.spec,manifest_archive_sha=self.index,roster_sha=self.ctx["sha"],
                         source_sha="c"*64,observations=self.path.name,measurements_sha=sha(self.path),
                         corpus=self.folder.name,ocr_sha=ocr["digest"],clock_sha=ocr["header"]["clock_sha"],
                         ocr_count=1,ocr_reads=0,board_qualified=True,start_us=80_000_000,
                         actual_start_us=80_000_000,video_origin_us=0,video_origin_pts=0,
                         origin_pts=2400,end_pts=2520,resolution=[1280,720],rate=[30,1],
                         timebase=[1,30],missing=0,layout="discs",reader="discs",live=24)
        self.receipt = self.root/"receipt.json"
        self.receipt.write_text(json.dumps(self.meta))

    def load(self, **edits):
        path = self.receipt
        path.write_text(json.dumps(dict(self.meta,**edits)))
        return recapture.load(self.root,self.ctx,self.manifest,
                              manifest_sha=self.index,receipt_sha=sha(path))

    def test_exact_capture_and_pinned_receipt(self):
        sample = self.load()
        self.assertEqual(sample.receipt_sha,sha(self.receipt))
        self.assertEqual(sample.crops["tick"].tolist(),[6])
        with self.assertRaisesRegex(ValueError,"receipt digest"):
            recapture.load(self.root,self.ctx,self.manifest,manifest_sha=self.index,receipt_sha="f"*64)
        self.manifest.write_text(json.dumps([self.spec,self.spec]))
        with self.assertRaisesRegex(ValueError,"receipt digest"):
            self.load()
        self.index = sha(self.manifest)
        with self.assertRaisesRegex(ValueError,"fixture"):
            self.load(manifest_archive_sha=self.index)

    def test_clock_position_source_sensor_and_path_mismatches_fail_closed(self):
        for key,value in (("ocr_count",3),("source_sha","1"*64),("roster_sha","f"*64),
                          ("ocr_sha","d"*64),("measurements_sha","e"*64),("clock_sha","e"*64),
                          ("origin_pts",2401),("end_pts",2519),("timebase",[1,60]),
                          ("start_us",81_000_000),("actual_start_us",80_010_000),
                          ("video_origin_us",1000),("video_origin_pts",1),
                          ("reader","triangles"),("resolution",[1920,1080]),("board_qualified",False),
                          ("live",22),("missing",2),("observations","../7-0000000000.npz"),
                          ("corpus","../ocr-0000000000")):
            with self.subTest(field=key),self.assertRaises(ValueError):
                self.load(**{key:value})

    def test_changed_lineup_cannot_borrow_old_registration(self):
        self.ctx["roster"][12] = self.ctx["roster"][11]
        with self.assertRaisesRegex(ValueError,"fixture"):
            self.load()

    def test_a_replacement_sensor_needs_its_own_receipt_and_live_exposure(self):
        self.observed.live[6]=False
        self.observed.meta["live_ticks"]=23
        self.path.unlink()
        self.observed.save(self.path)
        with self.assertRaisesRegex(ValueError,"asset digest"):
            self.load(live=23)
        with self.assertRaisesRegex(ValueError,"OCR exposures"):
            self.load(live=23,measurements_sha=sha(self.path))

    def test_repeated_or_moved_presentation_timestamp_rejected_even_with_updated_clock_hash(self):
        from hashlib import sha256
        obs = self.observed
        obs.pts[31] -= 1
        self.meta["clock_sha"] = sha256(obs.pts.tobytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,"presentation clock"):
            recapture._clock(self.meta,obs)
        obs.pts[:] = 2400+np.arange(len(obs.pts))
        obs.pts[32] += 1
        obs.pts[33] = np.iinfo(np.int64).min
        self.meta["missing"] = obs.meta["missing_pts"] = 1
        self.meta["clock_sha"] = sha256(obs.pts.tobytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,"source frame index"):
            recapture._clock(self.meta,obs)

    def test_signed_clock_validation_reuses_the_decoder_half_frame_jitter_rule(self):
        from hashlib import sha256
        obs = self.observed
        self.meta["rate"] = [30000,1001]
        self.meta["timebase"] = obs.meta["timebase"] = [1,90000]
        self.meta["origin_pts"] = obs.meta["origin_pts"] = 0
        self.meta["end_pts"] = obs.meta["end_pts"] = 360000
        self.meta["video_origin_us"] = 80_000_000
        obs.pts[:] = np.arange(120)*3000
        obs.pts[32] += 1540
        self.meta["clock_sha"] = sha256(obs.pts.tobytes()).hexdigest()
        recapture._clock(self.meta,obs)
        self.meta["rate"] = [60,1]
        with self.assertRaisesRegex(ValueError,"source frame index"):
            recapture._clock(self.meta,obs)


class PhysicalFrameTests(unittest.TestCase):
    def setUp(self):
        fresh = np.zeros((32,7),np.float32)
        fresh[:7] = [400,260,30,.97,43,91,124]
        fresh[:7,0] += 40*np.arange(7)
        self.fresh = fresh
        self.before = fresh.copy()
        self.before[:7,0] -= 4
        self.after = fresh.copy()
        self.after[:7,0] += 4
        self.original = fresh.copy()
        self.original[:7,0] += .5
        self.positions = np.full((22,2),[700,390],np.float32)
        self.positions[:7] = self.original[:7,:2]
        self.height = np.full(22,30/1.8)
        self.point = np.array([400,211])

    def frame(self):
        return phase(self.fresh,self.before,self.original,self.after)

    def body(self):
        return localize(self.frame(),self.positions,self.height,self.point)

    def test_correct_instant_rejects_both_adjacent_exposures(self):
        self.assertEqual(self.body(),(0,0,0,6))
        for shifted in (self.before,self.after):
            with self.subTest(offset=float(shifted[0,0])):
                self.assertIsNone(phase(self.fresh,self.before,shifted,self.after))
        self.assertIsNone(phase(self.fresh,self.original,self.original,self.original))

    def test_target_cannot_supply_its_own_phase_witnesses(self):
        self.before[3:7] = self.after[3:7] = self.original[3:7]
        self.assertIsNone(self.body())
        self.before[3,0] -= 4
        self.after[3,0] += 4
        self.assertEqual(self.body(),(0,0,0,3))

    def test_projected_rival_or_duplicate_body_vetoes_a_label(self):
        self.positions[20] = self.positions[0]+[3.,0.]
        self.assertIsNone(self.body())
        self.positions[20] = [740,300]
        self.original[14] = self.original[0]
        self.assertIsNone(self.body())
        self.original[14] = 0
        self.fresh[15] = self.fresh[0]
        self.assertIsNone(self.body())

    def test_foot_height_side_and_head_agree_on_the_same_body(self):
        self.original[0,2] += 8
        self.assertIsNone(self.body())
        self.original[0,2] -= 8
        self.original[0,4:7] = [255,255,255]
        self.assertIsNone(self.body())
        self.original[0,4:7] = self.fresh[0,4:7]
        self.positions[0,1] += 4
        self.assertIsNone(self.body())
        self.positions[0,1] -= 4
        self.point[1] -= 13
        self.assertIsNone(self.body())

    def test_no_invented_foot_at_odd_ticks_or_moved_source_time(self):
        obs = Observations.empty(7,24,(1,30),origin_pts=0)
        obs.pts[:] = np.arange(120)
        obs.live[:] = True
        obs.bodies[:] = self.fresh
        cap = recapture.Capture("",dict(rate=[30,1]),obs,{})
        bank = SimpleNamespace(timestamps=(np.arange(120)-2)/30.,
                               bodies=np.zeros((60,32,7),np.float32))
        bank.bodies[15:18] = self.before,self.original,self.after
        self.assertIsNotNone(aligned(cap,bank,6))
        self.assertIsNone(aligned(cap,bank,7))
        obs.cut[7] = True
        self.assertIsNone(aligned(cap,bank,6))
        obs.cut[7] = False
        obs.pts[32] -= 1
        self.assertIsNone(aligned(cap,bank,6))
        obs.pts[32] += 1
        bank.timestamps[32] += 1/30.
        self.assertIsNone(aligned(cap,bank,6))
        bank.timestamps[32] = 1.
        bank.timestamps[34] = np.nan
        self.assertIsNone(aligned(cap,bank,6))
