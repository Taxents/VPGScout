from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from siege_engine.benchmark_matchday import passes, timing
from siege_engine.vision.ball_probe import BallProbe, moving_candidates
from siege_engine.vision.observations import Observations


class BenchmarkTests(unittest.TestCase):
    def test_resolved_keeper_actions_use_pass_actor_and_preserve_the_denominator(self):
        from types import SimpleNamespace
        from siege_engine.benchmark_rescore import event_counts
        run=SimpleNamespace(
            participants=[(0,0,i,0,"GK" if i!=6 else "CB") for i in range(7)],
            events=[(i,0,0,0,0,0,0,0,kind,result) for i,(kind,result) in enumerate((
                ("pass","failure"), ("save","success"), ("pass","unresolved"),
                ("shot","success"), ("pass","success"), ("claim","success"),
                ("pass","success")))],
            credits=[(i,i,duty) for i,duty in enumerate(
                ("actor","actor","actor","keeper","receiver","actor","actor"))])
        self.assertEqual(event_counts(run)["keeper_actors"],3)

    def test_replay_has_distinct_jobs_and_counts_both_halves(self):
        from siege_engine.benchmark_rescore import inventory,single
        rows=[dict(mid=14,id=3,quality={}),dict(mid=14,id=4,quality={}),dict(mid=11,id=5)]
        inputs=[dict(mid=14,job=3),dict(mid=14,job=4)]
        self.assertEqual(list(inventory(rows,inputs)),[3,4,5])
        for bad in (inputs[-1:],inputs+[inputs[0]],inputs+[dict(mid=11,job=5)],
                    [dict(mid=15,job=3),inputs[1]]):
            with self.assertRaises(ValueError):
                inventory(rows,bad)
        with self.assertRaises(ValueError):
            inventory(rows+[dict(mid=1658021,id=6)],inputs)
        with TemporaryDirectory() as root:
            dest=Path(root).resolve()
            self.assertEqual(single(dest,"saved.npz"),dest/"saved.npz")
            for name in ("..","../escape","sub/cache","",str(dest/"abs")):
                with self.assertRaises(ValueError):
                    single(dest,name)

    def test_replay_checks_clock_and_keeps_dropped_live_ticks_separate(self):
        from types import SimpleNamespace
        from siege_engine.benchmark_rescore import compare
        def case(live,valid):
            return SimpleNamespace(meta=dict(match_id=7),pts=np.arange(4),live=np.array(live,bool),
                                   supported=np.array(valid,bool)[:,None])
        before=case([1,1,1,0],[1,1,0,0])
        after=case([1,0,1,1],[1,1,1,1])
        self.assertEqual(compare(before,after),dict(frozen_live=3,lost_live=1,added_live=1,prior=2,
                                                  retained=1,gained=1,lost=1,frozen_supported=2))
        after.pts[-1]+=1
        with self.assertRaises(AssertionError):
            compare(before,after)

    def test_strip_capture_never_writes_local_frames_or_overwrites_a_retried_job(self):
        from types import SimpleNamespace
        from siege_engine.benchmark_endurance import corpus_recorder
        with TemporaryDirectory() as root:
            create=corpus_recorder(Path(root))
            ctx=dict(mid=549725,sha="a"*64)
            job=SimpleNamespace(mid=ctx["mid"],id=4,spec=dict(source_type="local_file"))
            source=SimpleNamespace(key="123456789",sha="b"*64,offset_us=800000)
            self.assertIsNone(create(job,source,ctx))
            job.spec.update(source_type="twitch_vod",vod=source.key,roster_sha=ctx["sha"])
            a,b=create(job,source,ctx),create(job,source,ctx)
            self.assertNotEqual(a.directory,b.directory)
            self.assertEqual(a.header["source_sha"],source.sha)
            for key in ("http://example.invalid","123456789?sig=private","023456789"):
                source.key=key
                with self.assertRaises(ValueError):
                    create(job,source,ctx)

    def test_rating_receipt_uses_real_writer_not_latency_or_missing_timing(self):
        log=("Rating refresh ms. Inputs 41, ledger 540, cards 150, league 20, diff 117, "
             "writer 298, changed 222, total 1166")
        result=dict(**timing(1.47,log),writers=10,commits=114,slowest_ms=512.,busy_failures=0)
        self.assertTrue(passes(result))
        for key,bad in (("writer_ms",300),("refresh_s",1.5),("busy_failures",1),("commits",99),
                        ("writers",9),("changed_rows",0)):
            self.assertFalse(passes(dict(result,**{key:bad})))
        self.assertFalse(passes(timing(.4,"No change")))
        with self.assertRaises(ValueError):
            timing(1.2,log+log)

    def test_panel_probe_rejects_static_marks_gaps_and_cuts(self):
        full=np.zeros((5,8,3),np.float32)
        full[:,0]=[425.,468.,.99]
        full[:,1]=[362.,430.,.95]
        full[:,1,0]+=np.arange(5)*6
        cuts=np.zeros(10,bool)
        cuts[1]=True
        ix=np.array([0,1,2,5,8])
        rows,points=moving_candidates(full,ix,cuts)
        np.testing.assert_array_equal(rows,[1,2])
        np.testing.assert_array_equal(points,full[1:3,1])
        self.assertFalse(len(moving_candidates(full[:1],ix[:1],cuts)[0]))
        self.assertFalse(len(moving_candidates(full,ix,np.ones(10,bool))[0]))

    def test_opening_alternative_and_panel_stay_out_of_the_live_detector(self):
        for dark in (True,False):
            with TemporaryDirectory() as root:
                obs=Observations.empty(9,4,(1,30),clock="presentation",model="dark" if dark else "motion")
                obs.live[:]=[True,False,True,True]
                obs.pts[:]=np.arange(20)
                path=Path(root)/"measured.npz"
                obs.save(path)
                probe=BallProbe(alternate=True,panel=True)
                probe.begin(4)
                frames=np.arange(10)
                one=np.ones((10,8,3),np.float32)
                probe.undecided.append((frames,one,one*2))
                probe.panel_peaks[dark][0::5]=3
                probe.anchors[dark][:]=4
                self.assertEqual(probe.save(path,obs),3)
                with np.load(Path(root)/"measured-ball-probe.npz",allow_pickle=False) as data:
                    self.assertEqual(json.loads(str(data["meta"]))["source"],sha256(path.read_bytes()).hexdigest())
                    np.testing.assert_array_equal(data["pts"],obs.pts)
                    np.testing.assert_array_equal(data["alternate"][:5],1 if dark else 2)
                    np.testing.assert_array_equal(data["alternate"][5:10],0)
                    np.testing.assert_array_equal(data["panel"][2::5],0)
                    np.testing.assert_array_equal(data["panel"][5:10],0)
                    np.testing.assert_array_equal(data["anchor"][1],0)
                np.testing.assert_array_equal(obs.ball,0)
                with self.assertRaises(FileExistsError):
                    probe.save(path,obs)
