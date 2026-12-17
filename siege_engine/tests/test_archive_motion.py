"""An archived motion guide cannot stand in for archived camera exposures."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.scouting.archive_motion import ArchivePeaks,_copy_peaks,optional,read
from siege_engine.scouting.events import Analyse
from siege_engine.tracking.timeline import from_legacy
from .test_contacts import example,analyser


def fixture(root):
    folder=root/"scouting-reconstructions/6/measurements"
    folder.mkdir(parents=True)
    spec=dict(vod="345",start=310,hz=30,count=30,version=1)
    (folder/"source.json").write_text(json.dumps(spec))
    rows=[[None,[[480.,270.,.98]],[],[[480.,270.,31,.9,1,1,1]] if t%2==0 else None,[]]
          for t in range(30)]
    block=gzip.compress(json.dumps(rows).encode())
    (folder/"000000.json.gz").write_bytes(block)
    d=dict(id=6,persistent_slots=True,start=310,vod="345",fps=6,
           projection_model=dict(lens=.0002,ratio=.6),frames=[],
           scouting_provenance={"camera_blocks":{"000000.json.gz":sha256(block).hexdigest()}})
    for t in range(6):
        players=[[j,20.+j*3,40.,4] for j in range(22)]
        players[0]=[0,111.,64.,4]
        d["frames"].append(dict(live=True,team=players[:11],other=players[11:],
                 ball=[111.,64.,4],camera_pose=[52.5,34.,.10,.4],motion30=[[0,0]]*5))
    raw=json.dumps(d).encode()
    revision=sha256(raw).hexdigest()
    p=folder.parent/revision
    p.mkdir()
    (p/"timeline.json").write_bytes(raw)
    d["revision"]=revision
    return d,folder


class ArchivedMotionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.data,self.path=fixture(self.root)
        self.revision=self.data["revision"]
        self.track=from_legacy(self.data)

    def test_interleaved_source_terms_stay_on_nominal_grid(self):
        trace,proof=read(self.root,self.revision,self.track,self.data)
        self.assertEqual(proof["clock"],"legacy_grid")
        self.assertEqual(proof["contact"],13)
        self.assertTrue(np.all(trace.owner[1::2]==-1))
        self.assertTrue(trace.support(1,0))
        self.assertTrue(trace.support(2,0))
        self.assertTrue(trace.intervening(1,4,1,7))
        self.assertFalse(trace.intervening(1,4,0,7))
        np.testing.assert_allclose(trace.timestamps[2::5],self.track.time)
        np.testing.assert_allclose(trace.ball[2:28],self.track.xy[0,22][None,:].repeat(26,0),atol=.01)

    def test_raw_bank_is_unassigned_and_preserves_every_original_phase(self):
        baseline,_=read(self.root,self.revision,self.track,self.data)
        self.assertIsNone(baseline.peaks)
        trace,proof=read(self.root,self.revision,self.track,self.data,peaks=True)
        bank=trace.peaks
        self.assertEqual((bank.match_id,bank.clock,bank.revision),(6,"legacy_grid",self.revision))
        self.assertEqual(proof["raw_exposures"],30)
        self.assertEqual(bank.bodies.shape,(15,32,7))
        self.assertEqual(bank.radar.shape,(30,48,5))
        self.assertEqual(bank.ball.shape,(30,8,3))
        np.testing.assert_array_equal(bank.bodies[:,0,2],31)
        np.testing.assert_array_equal(bank.ball[:,0,0],480.)
        np.testing.assert_array_equal(bank.timestamps,baseline.timestamps)
        np.testing.assert_array_equal(trace.owner,baseline.owner)
        np.testing.assert_array_equal(trace.ball,baseline.ball)
        self.assertFalse(any(v.flags.writeable for v in (bank.ball,bank.bodies,bank.radar,bank.timestamps)))

    def test_no_narrowing_overflow_or_odd_source_body(self):
        bank=ArchivePeaks.empty(6,self.revision,np.zeros(30))
        for column,ix,value in ((2,0,[2,22,-1,0,1]),(2,0,[2,22,256,1,1]),(2,0,[1.5,0,0,0,1]),
                                (1,0,[480,270,float("nan")]),(3,1,[480,270,30,.96,2,2,2])):
            rows=[[None,[],[],[]] for _ in range(2)]
            rows[ix][column]=[value]
            with self.assertRaises(ValueError):
                _copy_peaks(bank,rows,0)
        rows=[[None,[],[],[]],[None,[[12,21,.9],[24,22,.8]],[[7,11,255,1,0]],[]]]
        _copy_peaks(bank,rows,4)
        np.testing.assert_array_equal(bank.radar[5,0],[7,11,255,1,0])
        np.testing.assert_array_equal(bank.ball[5,:2,0],[12,24])

    def test_missing_and_modified_measurements_never_use_playback_guides(self):
        for file in ("source.json","000000.json.gz"):
            with self.subTest(file=file):
                p=self.path/file
                before=p.read_bytes()
                p.write_bytes(before+b"x")
                trace,proof=optional(self.root,self.revision,self.track,self.data)
                self.assertIsNone(trace)
                self.assertEqual(proof["status"],"sensor_binding_refused")
                p.write_bytes(before)
        (self.path/"000000.json.gz").unlink()
        trace,proof=optional(self.root,self.revision,self.track,self.data)
        self.assertIsNone(trace)
        self.assertEqual(proof["status"],"sensor_files_unavailable")

    def test_swapped_clock_or_reconstruction_is_refused(self):
        self.track.pts[4]+=1
        self.assertIsNone(optional(self.root,self.revision,self.track,self.data)[0])
        self.track.pts[4]-=1
        p=self.path.parent/self.revision/"timeline.json"
        p.write_bytes(p.read_bytes()+b" ")
        self.assertIsNone(optional(self.root,self.revision,self.track,self.data)[0])

    def test_no_contact_from_a_cut_or_unmeasured_position(self):
        self.data["frames"][3]["cut"]=True
        self.data["frames"][4]["ball"][2]=7
        track=from_legacy(self.data)
        trace,_=read(self.root,self.revision,track,self.data)
        self.assertTrue((trace.owner[13:17]==-1).all())
        self.assertTrue((trace.owner[18:27]==-1).all())

    def test_legacy_contacts_cannot_be_attached_to_a_new_recording(self):
        trace,_=read(self.root,self.revision,self.track,self.data)
        t,_=example(n=6)
        with self.assertRaisesRegex(ValueError,"cannot be combined"):
            Analyse(t,analyser(t).identity,archive_trace=trace)
