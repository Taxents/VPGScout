import unittest
from .scouting_actions import decode
from .scouting_identity import solve
from .scouting_review import open_review, register, decide, undo, loss_summary


def fixture():
    frames=[]
    for i in range(8):
        team=[[k,24+k*12,32,1,1] for k in range(11)]
        other=[[k,24+k*12,42,1,1] for k in range(11)]
        frames.append(dict(live=True,team=team,other=other,ball=[24,32 if i<4 else 42,1]))
    return frames


class TestEngine(unittest.TestCase):
    def test_pipeline_resume_after_guard(self):
        from .scouting_pipeline import pipeline
        from .scouting_audit import DB,TRIALS,reader
        from unittest.mock import patch
        from pathlib import Path
        from contextlib import closing
        import tempfile,sqlite3
        with tempfile.TemporaryDirectory() as name:
            data=Path(name)
            db=data/"snapshot.sqlite"
            with closing(reader(DB)) as src,closing(sqlite3.connect(db)) as dst:
                src.backup(dst)
            calls=[]
            def guard():
                calls.append(1)
                if len(calls)==3:
                    raise InterruptedError()
            source=TRIALS/"noir"
            with self.assertRaises(InterruptedError):
                pipeline(db,[source],guard,offline=True)
            with closing(reader(data/"scouting-jobs.sqlite")) as c:
                self.assertEqual(c.execute("SELECT status FROM stages WHERE stage='names'").fetchone()[0],"paused")
            with patch("siege_ai_v2.scouting_controller_scan.guard"),patch(
                    "siege_ai_v2.hls_streamer.resolve_twitch_hls_url",side_effect=AssertionError("network")):
                output=pipeline(db,[source],lambda:None,offline=True)
                self.assertEqual((output.parent/"active.txt").read_text(),output.name)
                with closing(reader(data/"scouting-jobs.sqlite")) as c:
                    self.assertEqual(c.execute("SELECT count(*) FROM stages WHERE status='complete'").fetchone()[0],4)
                with self.assertRaises(ValueError):
                    pipeline(db,[source,source],lambda:None,offline=True)

    def test_registered_copy(self):
        from .scouting_pipeline import registered_copy,digest
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as name:
            data=Path(name)
            src=data/"test-input"
            (src/"measurements").mkdir(parents=True)
            (src/"timeline.json").write_text("{}")
            (src/"manifest.json").write_text("{}")
            (src/"measurements/000000.json.gz").write_bytes(b"test")
            rev=digest(src/"timeline.json")
            target=registered_copy(src,data,rev)
            self.assertTrue((target/"measurements/000000.json.gz").exists())
            (src/"timeline.json").write_text("changed")
            with self.assertRaises(ValueError):
                registered_copy(src,data,rev)

    def test_outcome_survives_identity_change(self):
        from .scouting_review import outcome,reviewed_rate
        c=open_review(":memory:")
        self.addCleanup(c.close)
        register(c,"a",7,self.frames,self.roster)
        first=decide(c,"a",0,0,4,10,"tester","fixture")
        self.assertIsNone(reviewed_rate(c,"a",10)["per_100"])
        label=outcome(c,"a",0,"loss","observer","open play")
        self.assertEqual(reviewed_rate(c,"a",10)["per_100"],100)
        second=decide(c,"a",0,0,4,11,"tester","changed name",first)
        self.assertIsNone(reviewed_rate(c,"a",10)["per_100"])
        self.assertEqual(reviewed_rate(c,"a",11)["losses"],1)
        undo(c,second,"tester","revert")
        self.assertEqual(reviewed_rate(c,"a",10)["losses"],1)
        with self.assertRaises(ValueError):
            outcome(c,"a",0,"retained","tester","stale")
        outcome(c,"a",0,"excluded","tester","restart",label)
        self.assertEqual(reviewed_rate(c,"a",10)["excluded"],1)
        self.assertIsNone(reviewed_rate(c,"a",10)["per_100"])

    def test_controller_evidence(self):
        from .scouting_marker_identity import infer
        raw=[[t,0,9,.9,200,100] for t in range(500)]
        reads=[dict(tick=t,x=200,y=90,uid=100) for t in [1,3,121,123,246,247]]
        marks=[dict(tick=t,slot=1,kit=0,colour=9) for t in range(400,409)]
        clubs={100:0,101:0,102:1}
        anchors=[dict(uid=101,slot=0,start=0,end=5),dict(uid=102,slot=12,start=2,end=8)]
        def result():
            return infer([(400,409,1)],marks,raw,reads,clubs,anchors)
        self.assertEqual(result()[0]["uid"],100)
        raw.extend([[t,1,9,.8,300,100] for t in range(9)])
        self.assertFalse(result())
        del raw[-9:]
        reads.append(dict(tick=103,x=200,y=90,uid=102))
        self.assertFalse(result())
        reads.pop()
        for r in reads[-2:]:
            r["tick"]+=150
        self.assertFalse(result())

    def test_controller_paths(self):
        from .scouting_continuity import paths
        marks=[dict(tick=t,slot=0,colour=8,kit=0) for t in range(13)]
        marks[5]["kit"]=1
        marks[9]["colour"]=9
        runs=list(paths([(0,3,0),(3,13,0)],marks))
        self.assertEqual([[r['tick'] for r in run] for run in runs],
                         [[0,1,2],[3,4],[6,7,8],[9],[10,11,12]])

    def test_identity_conflicts(self):
        from .scouting_links import groups
        clubs={10:0,11:0,20:1}
        spans=[(0,8,k) for k in (0,1,11)]
        observed=[dict(uid=u,slot=k,tick=t,kit=k//11,error=1)
                  for u,k in [(10,0),(11,1),(20,11)] for t in (0,2,4)]
        self.assertEqual(len(groups(spans,observed,clubs)),3)
        self.assertEqual(groups(spans,observed[:-3],clubs),[])
        observed[0]['kit']=1
        self.assertEqual(groups(spans,observed,clubs),[])
        observed[0]['kit']=0
        collision=observed+[dict(observed[0],uid=11)]
        self.assertFalse(groups(spans,collision,clubs))
        spans.append((0,8,2))
        duplicate=observed+[dict(o,slot=2) for o in observed[:3]]
        self.assertFalse(groups(spans,duplicate,clubs))

    def test_source_contacts(self):
        from .scouting_contacts import source_changes,endpoint
        trace={i:([i,0],0 if i<=12 else 11 if i>=20 else None) for i in range(2,34)}
        for i in range(3,34,2):
            trace[i]=([i,0],None)
        frames=fixture()
        self.assertEqual(len(source_changes(trace,frames)),1)
        self.assertFalse(source_changes(trace,frames,[3]))
        frames[3]["cut"]=True
        self.assertFalse(source_changes(trace,frames))
        frames[3]["cut"]=False
        trace[16]=([16,0],3)
        self.assertFalse(source_changes(trace,frames))
        for t in range(13,20):
            trace[t]=None
        self.assertFalse(source_changes(trace,frames))
        self.assertFalse(endpoint({2:([0,0],0),4:([0,0],2),6:([0,0],0)},0,2,7))

    def test_calibration(self):
        from .scouting_calibration import evaluate,rate
        self.assertIsNone(rate(0,0,1,1))
        self.assertEqual(rate(3,6,1,1)["mean"],.5)
        self.assertEqual(evaluate([],[],[])["status"],"withheld")
        rows=[dict(fixture=i,uid=1,source=str(i),clubs=[i,i+40],role="DM",component="support",
                   blinded=True,scouts={"a":i,"b":i},identity_verified=True,eligible=5,
                   kickoff=i*2,available_at=i*2+1,features={"x":i},raw_baseline=0) for i in range(10)]
        result=evaluate(rows[:6],rows[6:],["x"])
        self.assertGreater(result["improvement"][0],0)
        self.assertFalse(result["publication"])
        self.assertIsNone(result["vpg_comparison"])
        rows[-1]["vpg_baseline"]=8.5
        result=evaluate(rows[:6],rows[6:],["x"])
        self.assertEqual(result["vpg_comparison"]["participants"],1)
        self.assertGreater(result["worst_leave_one_fixture_out"],0)
        rows[-1]["clubs"][0]=1
        with self.assertRaises(ValueError):
            evaluate(rows[:6],rows[6:],["x"])

    def test_resume(self):
        from .scouting_refresh import refresh
        from pathlib import Path
        from unittest.mock import patch
        import tempfile,sqlite3,json,hashlib
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            db=root/"test.sqlite"
            sqlite3.connect(db).close()
            rev=hashlib.sha256(b"{}").hexdigest()
            (root/"manifest.json").write_text(json.dumps(dict(fixture=1,revision=rev)))
            (root/"timeline.json").write_bytes(b"{}")
            def export(source,copy):
                folder=copy.parent/"scouting-evidence/1"
                folder.mkdir(parents=True)
                for page in ("home","away","index"):
                    (folder/(page+".html")).write_text(rev)
            with patch("siege_ai_v2.scouting_refresh.publish",side_effect=export):
                self.assertEqual(refresh(db,[root],lambda:True)[0]["status"],"paused")
                self.assertEqual(refresh(db,[root])[0]["status"],"built")
                self.assertEqual(refresh(db,[root])[0]["status"],"cached")
                page=root/"scouting-evidence/1/index.html"
                page.write_text("corrupt")
                self.assertEqual(refresh(db,[root])[0]["status"],"built")
                (root/"timeline.json").write_bytes(b"broken")
                self.assertEqual(refresh(db,[root])[0]["status"],"failed")
                self.assertEqual(page.read_text(),rev)

    def setUp(self):
        self.frames=fixture()
        self.roster={0:[10,11],1:[20]}

    def test_control(self):
        self.assertEqual(decode(self.frames)["outcomes"],dict(turnover=1,unresolved=1))
        for field in ("cut","restart","stop"):
            frames=fixture()
            frames[4][field]=True
            self.assertNotIn("turnover",decode(frames)["outcomes"])
        for f in self.frames[:4]:
            f["ball"][2]=6
        self.assertNotIn("turnover",decode(self.frames)["outcomes"])

    def test_anchors(self):
        cues=[dict(uid=10,tick=t,slot=0,source=str(t),family=family)
              for t,family in [(0,"hud"),(7,"controller")]]
        self.assertEqual(solve(self.frames,self.roster,cues)[0]["uid"],10)
        collision=cues+[dict(c,slot=1) for c in cues]
        self.assertFalse(any(x["uid"] for x in solve(self.frames,self.roster,collision)))
        self.frames[4]["cut"]=True
        self.assertFalse(any(x["uid"] for x in solve(self.frames,self.roster,cues)))

    def test_rollback(self):
        c=open_review(":memory:")
        self.addCleanup(c.close)
        register(c,"a",7,self.frames,self.roster)
        first=decide(c,"a",0,0,4,10,"tester","fixture")
        before=loss_summary(c,"a",10)
        self.assertEqual(before["losses"],1)
        with self.assertRaises(ValueError):
            decide(c,"a",1,0,4,10,"tester","collision")
        with self.assertRaises(ValueError):
            decide(c,"a",0,0,4,20,"tester","wrong side",first)
        second=decide(c,"a",0,0,4,11,"tester","correct",first)
        self.assertEqual(loss_summary(c,"a",10)["starts"],[])
        self.assertEqual(loss_summary(c,"a",11),before)
        undo(c,second,"tester","reverse")
        self.assertEqual(loss_summary(c,"a",10),before)
        self.assertEqual(loss_summary(c,"a",11)["starts"],[])
        with self.assertRaises(ValueError):
            undo(c,second,"tester","stale")
