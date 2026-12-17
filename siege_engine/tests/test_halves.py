"""Independent, clock-bound halves, including clips on either side of the break."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine import jobs
from siege_engine.media.clips import _range
from siege_engine.media.halves import assemble, solve_pair, _part
from siege_engine.scouting.attribution import Cue
from siege_engine.scouting.recognition import gate
from siege_engine.store import canonical, digest, install, write
from siege_engine.tracking.timeline import Timeline, LIVE, RADAR, CUT, checksum
from siege_engine.vision.board import match_clocks
from siege_engine.vision.observations import Observations


def recording(second=False):
    n=2160
    den=15360 if second else 90000
    origin=1102 if second else 267821
    first=2700 if second else 0
    anchors=[[i,first+round(i*1.25)] for i in range(0,n,24)]
    anchors[-1]=[n-2,first+2703]
    change=dict(team="AWAY" if second else "HOME",score="1-1" if second else "1-0",timestamp_s=200.)
    board=dict(anchors=anchors,scoreboard=["AAA","BBB"],teams_match=True,clock_reset=False,
               opening_score="1-0" if second else "0-0", observed_score=change["score"],changes=[change])
    data=Observations.empty(36,n,[1,den],origin_pts=origin,end_pts=origin+360*den,
                            start_us=0,vod="",clock="presentation",board=board)
    data.pts[:]=origin+np.arange(5*n)*(den//30)
    data.pts[4]=np.iinfo(np.int64).min
    data.live[:]=True
    data.cut[0]=True
    data.reads=[dict(tick=120,uid=12)]
    return data


def fake_solve(o,media,pulse=None):
    t=Timeline.empty(36,o.pts[2::5],o.meta["timebase"],origin_pts=o.meta["origin_pts"],
                     pose_ticks=0,media=media)
    t.flags[:]=LIVE
    t.source[:]=RADAR
    t.xy[:]=[52.5,34.]
    t.xy[:,11,1]=21
    t.repairs=[[11,28,30,27,30,5]]
    t.meta["pitch_metric"]=[[1,4,.97,.99,.8,.2,.96,.98,.85,.25,17,14]]
    t.disputes[20]=np.uint32((1<<11)|(1<<22))
    return t,{}


class HalfTests(unittest.TestCase):
    def setUp(self):
        self.ctx=dict(mid=36,score=[1,1],sha="roster")
        self.raw=[("a"*64,recording()),("b"*64,recording(True))]
        self.sha=digest(["local-halves-v1",*[sha for sha,o in self.raw]])

    def solve(self,obs,sides=(0,1)):
        votes=[(side,[Cue(i*11,12,120,"handle")],{}) for i,side in enumerate(sides)]
        with patch("siege_engine.tracking.revision.reconstruct",side_effect=fake_solve), \
             patch("siege_engine.scouting.recognition.bind",side_effect=votes):
            return solve_pair(obs,self.ctx,self.sha,lambda:None)

    def test_worker_progress_and_measurement_cache_are_per_pair(self):
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace
        from siege_engine.benchmark_endurance import keep_inputs
        from siege_engine.pipeline import Pipeline
        for _,obs in self.raw:
            obs.meta["vision_package"]="1"*64
        parts=tuple(SimpleNamespace(sha=sha,obs=o) for sha,o in self.raw)
        source=SimpleNamespace(parts=parts,sha=self.sha)
        job=SimpleNamespace(mid=36,id=54)
        history=[]
        def capture(c,j,part,update):
            for percent in (10,43,76):
                update(percent,"Reading match")
            return self.ctx,part.obs
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            pipe=Pipeline(Path(tmp)/"trial.sqlite",None)
            pipe._capture_part=capture
            files=keep_inputs(pipe,Path(tmp),pool)
            ctx,joined=pipe._capture(None,job,source,lambda p,s:history.append((p,s)))
            self.assertEqual(joined.meta["vision_package"],"1"*64)
            self.assertEqual(len(files),1)
            info=files[0].result()
            self.assertEqual(info["media"],self.sha)
            restored=Observations.load(Path(tmp)/"measurements"/info["name"])
            np.testing.assert_array_equal(joined.pts,restored.pts)
            self.assertEqual(len(restored.meta["segments"]),2)
        self.assertEqual(history,[(i,"Reading match") for i in [10,26,43,43,59,76]])

    def test_cannot_join_changed_identity_input(self):
        first,second=(x[1] for x in self.raw)
        first.meta["vocabulary_sha"]="a"*64
        with self.assertRaisesRegex(ValueError,"fixture handles"):
            assemble(self.raw,self.ctx)
        second.meta["vocabulary_sha"]="a"*64
        self.assertEqual(assemble(self.raw,self.ctx).meta["vocabulary_sha"],"a"*64)
        second.meta["vocabulary_sha"]="b"*64
        with self.assertRaisesRegex(ValueError,"fixture handles"):
            assemble(self.raw,self.ctx)

    def test_goal_area_markers_preserve_source_side_and_missing_bank_is_distinct(self):
        first,second=(x[1] for x in self.raw)
        first.keeper_marks=np.zeros((len(first.live),2,5),np.uint8)
        first.keeper_marks[2,0]=[25,60,3,200,30]
        with self.assertRaisesRegex(ValueError,"keeper_marks"):
            assemble(self.raw,self.ctx)
        second.keeper_marks=np.zeros_like(first.keeper_marks)
        second.keeper_marks[2,1]=[202,68,4,255,1]
        joined=assemble(self.raw,self.ctx)
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"pair.npz"
            joined.save(p)
            actual=Observations.load(p)
        self.assertFalse(actual.keeper_marks[2,1].any())
        self.assertFalse(actual.keeper_marks[len(first.live)+2,0].any())
        for (_,original),segment in zip(self.raw,actual.meta["segments"],strict=True):
            np.testing.assert_array_equal(_part(actual,segment).keeper_marks,original.keeper_marks)

    def test_numeric_status_panels_are_independent_across_half_time(self):
        first,second=(x[1] for x in self.raw)
        first.meta["status"]=[dict(tick=120,uid=12,number=9,q=.91,side=1)]
        second.meta["status"]=[dict(tick=120,uid=20,number=9,q=.93,side=0)]
        obs=assemble(self.raw,self.ctx)
        self.assertEqual([r["tick"] for r in obs.meta["status"]],[120,120+len(first.live)])
        for segment,src in zip(obs.meta["segments"],(first,second),strict=True):
            self.assertNotIn("status",segment["meta"])
            self.assertEqual(_part(obs,segment).meta["status"],src.meta["status"])

    def test_shape_version_requires_two_compatible_halves_and_updates_history(self):
        from siege_engine.tracking.revision import fingerprints
        first,second=(x[1] for x in self.raw)
        for half in (first,second):
            half.keeper_marks=np.zeros((len(half.live),2,5),np.uint8)
        previous=fingerprints(assemble(self.raw,self.ctx))
        first.meta["keeper_marks"]={"aperture":"ring-triangle-v1"}
        first.seal_keeper_marks()
        with self.assertRaisesRegex(ValueError,"goal-area"):
            assemble(self.raw,self.ctx)
        second.meta["keeper_marks"]={"aperture":"ring-triangle-v1"}
        second.seal_keeper_marks()
        joined=assemble(self.raw,self.ctx)
        self.assertNotEqual(joined.meta["keeper_marks"]["binding"],second.meta["keeper_marks"]["binding"])
        for part in joined.meta["segments"]:
            _part(joined,part)._check_keeper_marks()
        self.assertNotEqual(fingerprints(joined),previous)
        joined._check_keeper_marks()
        joined.meta["segments"][1]["meta"].pop("keeper_marks")
        with self.assertRaisesRegex(ValueError,"goal-area"):
            joined._check_keeper_marks()
        first.keeper_marks=None
        with self.assertRaisesRegex(ValueError,"goal-area"):
            first._check_keeper_marks()

    def test_goal_area_binding_detects_valid_but_stale_measurements_and_clocks(self):
        o=self.raw[0][1]
        o.meta["keeper_marks"]={"aperture":"ring-triangle-v1"}
        o.keeper_marks=np.zeros((len(o.live),2,5),np.uint8)
        o.keeper_marks[2,0]=[25,60,3,200,30]
        with self.assertRaisesRegex(ValueError,"Stale"):
            o._check_keeper_marks()
        o.seal_keeper_marks()
        o.meta.update(vod="1",start_us=20,vision_package="deployed")
        o._check_keeper_marks()
        with self.assertRaisesRegex(ValueError,"reseal"):
            o.seal_keeper_marks()
        for array,index in ((o.pts,14),(o.cut,7),(o.live,4),(o.radar,(12,2,1)),(o.keeper_marks,(2,0,1))):
            old=array[index]
            array[index]=int(old)^1
            with self.assertRaisesRegex(ValueError,"Stale"):
                o._check_keeper_marks()
            array[index]=old
        o.meta["match_id"]+=1
        with self.assertRaisesRegex(ValueError,"Stale"):
            o._check_keeper_marks()

    def test_numeric_status_panels_reject_invalid_or_duplicate_observations(self):
        second=self.raw[1][1]
        second.meta["status"]=[dict(tick=120,uid=20,number=9,q=.93,side=0)]
        for invalid in (dict(tick=-1),dict(uid=0),dict(side=2),dict(q=float("nan")),dict(crop="private")):
            row=second.meta["status"][0]
            second.meta["status"]=[dict(row,**invalid)]
            with self.assertRaisesRegex(ValueError,"status panel"):
                assemble(self.raw,self.ctx)
            second.meta["status"]=[row]
        second.meta["status"]*=2
        with self.assertRaisesRegex(ValueError,"status panel"):
            assemble(self.raw,self.ctx)

    def test_exact_native_timestamps_reversed_teams_and_hard_seam(self):
        obs=assemble(self.raw,self.ctx)
        n=len(self.raw[0][1].live)
        for part,(_,source) in zip(obs.meta["segments"],self.raw,strict=True):
            original=_part(obs,part)
            np.testing.assert_array_equal(original.pts,source.pts)
            self.assertEqual(original.reads,source.reads)
        self.assertTrue(obs.meta["board"]["qualified"])
        self.assertEqual([r["timestamp_s"] for r in obs.meta["board"]["changes"]],[200.,560.])
        t,_,orientation,cues,_,_=self.solve(obs)
        self.assertEqual(orientation,0)
        self.assertEqual([(c.slot,c.tick) for c in cues],[(0,120),(0,n+120)])
        self.assertEqual(t.xy[n,0,1],21)
        self.assertEqual(t.disputes[n+20],1|(1<<22))
        self.assertEqual(t.repairs[-1],[0,n+28,n+30,n+27,n+30,5])
        self.assertEqual(t.meta["pitch_metric"][1][:2],[n+1,n+4])
        self.assertEqual(t.meta["pitch_metric"][0][2:],t.meta["pitch_metric"][1][2:])
        self.assertTrue(t.flags[n]&CUT)
        self.assertAlmostEqual(t.time[n],360+2/30)
        self.assertTrue(np.array_equal(obs.pts[2::5],t.pts))
        self.assertEqual(gate(t,self.ctx,orientation,obs.meta),[])
        self.assertNotIn(n-1,match_clocks(obs.meta,2*n))
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"joined.npz"
            check=Timeline.load(path,t.save(path))
            self.assertEqual(check.meta["local_parts"][1]["start_us"],360000000)
            self.assertEqual(check.summary()["player_jumps"],0)

    def test_score_or_team_conflict_never_credits_an_unseen_half(self):
        b=self.raw[1][1].meta["board"]
        for key,bad in (("opening_score","0-0"),("observed_score","1-0"),
                        ("scoreboard",["BBB","AAA"]),("clock_reset",True),("anchors",[])):
            with self.subTest(key=key),patch.dict(b,{key:bad}):
                obs=assemble(self.raw,self.ctx)
                self.assertFalse(obs.meta["board"]["qualified"])
                self.assertEqual(obs.meta["board"]["changes"],[])
        obs=assemble(self.raw,self.ctx)
        t,_,orientation,cues,_,_=self.solve(obs,(0,None))
        self.assertIsNone(orientation)
        self.assertEqual(cues,[])
        self.assertIn("Participant sides unresolved",gate(t,self.ctx,orientation,obs.meta))
        with self.assertRaises(ValueError):
            solve_pair(obs,self.ctx,"wrong",lambda:None)
        with self.assertRaises(ValueError):
            assemble(self.raw[:1]*2,self.ctx)


class FileTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.a=self.root/"one.mp4"
        self.b=self.root/"two.mp4"
        self.a.write_bytes(b"first")
        self.b.write_bytes(b"second")
        self.c=sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        install(self.c)

    @patch("siege_engine.jobs.context",return_value={"sha":"roster"})
    def test_pair_is_one_idempotent_job_and_both_files_are_checked(self,context):
        def submit(**kw):
            return jobs.submit(self.c,36,path=self.a,second_path=self.b,**kw)
        job=submit()
        self.assertFalse(job["existing"])
        self.assertTrue(submit()["existing"])
        with self.assertRaises(ValueError):
            jobs.submit(self.c,36,path=self.a,second_path=self.a)
        with self.assertRaises(ValueError):
            submit(duration=250)
        with self.assertRaises(ValueError):
            jobs.submit(self.c,36,vod=98765,second_path=self.b)
        claimed=jobs.claim(self.c,"test",selected=job["id"])
        with write(self.c):
            claimed.inputs(self.c)
        self.b.write_bytes(b"changed")
        with self.assertRaises(jobs.Cancelled),write(self.c):
            claimed.inputs(self.c)

    def test_clips_use_the_right_file_with_original_time_and_checksum(self):
        c=self.c
        parts=[]
        for i,path in enumerate((self.a,self.b)):
            sha=checksum(path)
            parts.append(dict(source=sha,start_us=i*120000000,end_us=(i+1)*120000000))
            c.execute("""INSERT INTO vod_match_segments(source_key,match_id,source_type,location,source_sha,
                stream_index,timebase_num,timebase_den,start_pts,end_pts,boundaries_json,camera_state)
                VALUES(?,36,'local_file',?,?,0,1,1,0,120,'[]','eligible')""",(sha,str(path),sha))
        sha=digest(["local-halves-v1",*[p["source"] for p in parts]])
        key="pair:"+sha
        data=canonical(dict(diagnostics=dict(local_parts=parts)))
        c.execute("INSERT INTO match_video_runs VALUES("+",".join("?"*20)+",CURRENT_TIMESTAMP)",
                  (36,"e"*64,key,"local_file",sha,"roster","key","3","lg","S20","2026-01-03",
                   11,9,9,2,"file","sha",.1,"PUBLISHED",data))
        c.execute("INSERT INTO video_active VALUES(36,?)",("e"*64,))
        def clip(at):
            return _range(c,self.root,"local_file",key,36,at,lambda:None)
        for t,file,at in ((30.,self.a,24.5),(119.,self.a,111.),(121.,self.b,0.),(150.,self.b,24.5)):
            with clip(t) as (p,x):
                self.assertEqual((p,x),(file,at))
        self.b.write_bytes(b"other")
        with self.assertRaises(ValueError),clip(150.):
            self.fail("A changed source was accepted")
