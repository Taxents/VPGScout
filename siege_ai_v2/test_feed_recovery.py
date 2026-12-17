"""Source selection, temporal appearance and penalty camera regressions."""
import copy
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from . import recovery_appearance as appearance
from . import recovery_spot as penalty
from . import recovery_restart as restart
from . import recovery_finishes as finish
from . import scouting_ball_scan as scan
from .scouting_report_cache import active_sources
from .scouting_spot_scan import measurements,windows


class BallAppearance(unittest.TestCase):
    def test_isolated_false_peaks_do_not_outrank_a_visible_trajectory(self):
        points=[[[200+3*t,201,.95]] for t in range(13)]
        points[6].insert(0,[100,50,.9999])
        original=copy.deepcopy(points)
        out=appearance.coherent(points,np.zeros(13))
        self.assertEqual(points,original)
        self.assertEqual(out[6],[[218,201,.95]])
        self.assertTrue(all(v[0][2]<=.95 for v in out))

    def test_no_support_across_cuts_or_inactive_frames(self):
        frames=[dict(live=True),dict(live=False),dict(live=True),dict(live=True,cut=True)]
        markers=appearance.boundaries(frames)
        self.assertEqual(markers,[1,2,3])
        ids=appearance.segment_ids(markers,20)
        p=[[[12,14,.9]]]*10+[[],[],[],[],[[12,14,.9]]]+[[[12,14,.9]]]*5
        self.assertEqual(appearance.coherent(p,ids)[14],[])
        with self.assertRaises(ValueError):appearance.segment_ids([0,5],20)
        with self.assertRaises(ValueError):appearance.coherent([[[1,2,float("nan")]]],np.zeros(1))
        with self.assertRaises(ValueError):appearance.apply([[0,[],1]],dict(appearance=dict(
            decision=dict(selected=True,segments=[]),rows=[])))

    def test_camera_is_optional_with_no_decision(self):
        rows=[[0,[[50,50,.9]],[]]]
        self.assertIs(appearance.apply(rows,None),rows)
        self.assertIs(appearance.apply(rows,dict(appearance=dict(decision=dict(selected=False)))),rows)

    def test_replacement_requires_more_than_raw_coverage(self):
        standard=dict(anchors=200,near=25,strong=7,top=3,minutes=1,wrong=135)
        candidate=dict(anchors=200,near=122,strong=112,top=70,minutes=7,wrong=82)
        self.assertTrue(appearance.better(standard,candidate))
        for kw in [dict(anchors=190),dict(minutes=3),dict(top=34),dict(wrong=138),dict(strong=43)]:
            self.assertFalse(appearance.better(standard,dict(candidate,**kw)))
        self.assertFalse(appearance.better(candidate,standard))
        self.assertFalse(appearance.weak(dict(standard,anchors=40)))

    def test_verify_blocks_and_clock(self):
        payload=dict(index=["q",0,2],rows=[[],[]],checksum=scan.digest([[],[]]))
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/"out.gz"
            path.write_bytes(gzip.compress(scan.encode(payload)))
            checksum=sha256(path.read_bytes()).hexdigest()
            self.assertEqual(scan.read_block(path,payload["index"],checksum),[[],[]])
            with self.assertRaises(ValueError):scan.read_block(path,["q",2,4],checksum)
            with self.assertRaises(ValueError):scan.read_block(path,payload["index"],"0"*64)
            payload["rows"][0]=[[2,2,.8]]
            path.write_bytes(gzip.compress(scan.encode(payload)))
            with self.assertRaises(ValueError):scan.read_block(path,payload["index"])


class PenaltyCamera(unittest.TestCase):
    @staticmethod
    def example():
        fs=[dict(live=True,cut=False,ball=[34.3,64,7]) for _ in range(86)]
        for f in fs[:10]:f["camera_pose"]=[12,32,.08,.75]
        fs[10]["cut"]=fs[40]["cut"]=True
        for f in fs[40:]:f["camera_pose"]=[52,38,.1,.6]
        views=[[105,[[640,420+i,13,14,140,203]]] for i in range(19)]
        views[-1][0]=19
        views.extend([[12,[[646,371,12,12,119,164]]]]+[[105,[]]for _ in range(10)])
        bars=[[i,480,800,230]for i in range(10,32)]
        proof=dict(kind="front_kick",first=10,begin=10,last=39,score_read=48,display="1-0",
                   bars=bars,observed=views,markers=[[9,7,1,1,0,1,13,1]for _ in range(23)]+[[0]*8 for _ in range(7)])
        return fs,proof

    def test_spot_location_scan(self):
        import cv2
        image=np.zeros((720,1280,3),np.uint8)
        image[:]=[34,117,65]
        cv2.circle(image,(640,424),8,(33,28,30),-1)
        cv2.circle(image,(641,421),3,(247,247,247),-1)
        body,items=measurements(image)
        self.assertGreater(body,70)
        self.assertLess(abs(items[0][0]-640),2)
        with self.assertRaises(ValueError):measurements(image[:360])

    def test_scan_requires_score_and_repeated_goal_frame(self):
        meta={"source_screen":{"coverage":{"score_changes":[dict(score="1-0",timestamp_s=25)]}}}
        panels=[{} for _ in range(170)]
        self.assertEqual(list(windows(meta,panels)),[])
        for i in range(101,114):panels[i]["goal"]=[480,800,220]
        self.assertEqual(list(windows(meta,panels)),[[101,150,150,"1-0"]])

    def test_penalty_recognition_and_reversible_finish(self):
        frames,proof=self.example()
        original=copy.deepcopy(frames)
        result=restart.proposal(frames,proof)
        self.assertEqual(result["summary"]["held"],28)
        restart.apply(frames,proof,result)
        self.assertEqual(frames[28]["review_phase"],"penalty_setup")
        self.assertEqual(frames[31]["ball"][2],7)
        data=dict(frames=frames,projection_model={},phases=dict(goals=[]))
        outcome=finish.recover(data,[],[],[dict(timestamp_s=8,score="1-0")])
        self.assertEqual(outcome["penalty"],1)
        self.assertEqual(data["phases"]["finishes"][0]["at"],31)
        restored=restart.restore_and_check(finish.restore_and_check(frames))
        self.assertEqual(restored,original)
        frames[31]["finish_check"]["at"]=30
        with self.assertRaises(ValueError):finish.restore_and_check(frames)

    def test_no_shot_from_camera_or_score_alone(self):
        for kind in ("missing","movement","wrong_side","hud","replay","still","cut","spot","zoom"):
            fs,p=self.example()
            if kind=="missing":p["bars"]=[]
            if kind=="movement":p["observed"][19][1]=[]
            if kind=="wrong_side":
                for f in fs[:10]:f["camera_pose"][0]=89
            if kind=="hud":p["markers"][-7:]=p["markers"][:7]
            if kind=="replay":
                fs.extend(copy.deepcopy(fs[-20:]))
                p["score_read"]=95
            if kind=="still":p["observed"][22]=p["observed"][18]
            if kind=="cut":fs[21]["cut"]=True
            if kind=="spot":p["markers"]=[[a,b,c,0,*other] for a,b,c,d,*other in p["markers"]]
            if kind=="zoom":p["bars"]=[[t,l,r,130]for t,l,r,y in p["bars"]]
            self.assertIsNone(penalty.solve(fs,p),kind)


class FeedChoice(unittest.TestCase):
    def test_select_latest_complete_report_across_multiple_feeds(self):
        with tempfile.TemporaryDirectory() as work:
            data=Path(work)
            db=data/"history.db"
            for name in ("left","right"):
                rev=sha256(name.encode()).hexdigest()
                root=data/"scouting-intake"/name
                path=root/rev
                path.mkdir(parents=True)
                (path/"manifest.json").write_text(json.dumps(dict(fixture=23,revision=rev)))
                (path/"timeline.json").write_bytes(name.encode())
                (root/"active.txt").write_text(rev)
            with self.assertRaises(ValueError):active_sources(db,data/"trials")
            folder=data/"scouting-evidence"/"23"
            folder.mkdir(parents=True)
            record=dict(fixture=23,revision=rev,key="b"*64,files={"index.html":sha256(b"page").hexdigest()})
            (folder/"index.html").write_bytes(b"page")
            (folder/"refresh.json").write_text(json.dumps(record))
            self.assertEqual(active_sources(db,data/"trials"),[path])
            (folder/"index.html").write_bytes(b"broken")
            with self.assertRaises(ValueError):active_sources(db,data/"trials")


class FixedCameraKick(unittest.TestCase):
    def setUp(self):
        from .recovery_placed import proposals
        from .recovery_routes import encode
        fs=[dict(live=True,cut=False,camera_pose=[66.,34.,.10,.9],
                 ball=[*encode([65.+t*.4,33.]),7]) for t in range(40)]
        fs[-1]["ball"][2]=1
        rows=[[[],[],[],[]] for _ in range(5*len(fs))]
        for t in range(33):
            rows[5*t+2][1]=[[480+max(0,t-28)*33,270,.96]]
            rows[5*t+2-t%2][3]=[[480+max(0,29-t)*8,274,31,.94]]
        self.frames=fs
        self.rows=rows
        self.model=dict(lens=.0012,ratio=.4)
        self.clock=[[0,783],[3,786]]
        self.proof,=proposals(fs,rows,self.model,self.clock)

    def test_move_only_unknowns_and_leave_second_leg_unresolved(self):
        fs=copy.deepcopy(self.frames)
        p=restart.proposal(fs,self.proof)
        restart.apply(fs,self.proof,p)
        self.assertEqual(fs[28]["review_phase"],"restart")
        self.assertNotIn("review_phase",fs[29])
        self.assertEqual(fs[28]["ball"],fs[12]["ball"])
        self.assertNotEqual(fs[28]["ball"],fs[29]["ball"])
        self.assertEqual([x["ball"][2] for x in fs],[6]*33+[7]*6+[1])
        self.assertEqual(restart.restore_and_check(json.loads(json.dumps(fs))),self.frames)
        fs[8]["ball"][0]+=1
        with self.assertRaises(ValueError):restart.restore_and_check(fs)

    def test_require_clock_runup_and_physical_departure(self):
        from .recovery_placed import proposals
        self.assertFalse(list(proposals(self.frames,self.rows,self.model,None)))
        for override in (dict(clock=[[0,2100],[18,2124]]),dict(boots=[[[500.,270.]]]*8),
                         dict(exit=[[[480.,270.,1.]]]*4),dict(exit=[[]]*4)):
            self.assertIsNone(restart.proposal(self.frames,dict(self.proof,**override)))

    def test_refuse_new_anchor_cut_phase_or_registration_drift(self):
        for t,override in [(7,dict(ball=[127.,64.,4])),(21,dict(stop=True)),
                           (34,dict(cut=True)),(28,dict(review_phase="throw_in"))]:
            frames=copy.deepcopy(self.frames)
            frames[t].update(override)
            self.assertIsNone(restart.proposal(frames,self.proof))
        for f in self.frames[9:17]:f["camera_pose"][0]+=8.
        self.assertIsNone(restart.proposal(self.frames,self.proof))


class ThrowAlongLine(unittest.TestCase):
    def setUp(self):
        # Numeric excerpt of a short throw underneath the HUD. The first
        # three image "contacts" were at an indicator well inside the field.
        from .recovery_short_throw import releases
        poses=[[34.2004,41.4994,.09744],[34.2263,41.5118,.09711],[34.2485,41.536,.09674],
               [34.2422,41.5874,.09635],[34.1686,41.6887,.09595],[34.0023,41.8237,.09578],
               [33.7211,42.0094,.09608],[33.279,42.2032,.09631],[32.4964,42.3875,.09645],
               [31.4231,42.5235,.09610],[30.2041,42.617,.09543],[28.9783,42.6826,.09491]]
        old=[[65.089,89.273,5],[67.596,90.615,5],[70.103,91.958,4],[70.3,91.922,4],
             [69.736,92.231,4],[69.599,98.208,2],[69.224,106.959,2],[67.501,112.299,4],
             [63.62,110.779,4],[59.641,109.559,4],[56.231,109.273,4],[56.115,109.495,5]]
        self.frames=[dict(live=True,cut=False,camera_pose=[*o,.9],ball=b) for o,b in zip(poses,old)]
        row=[[0,[],[],[]] for _ in range(60)]
        for t,body in enumerate([[390,499,30,.79],[389,497,24,.54],[389,498,26,.44],
                                 [392,494,26,.41],[398,494,27,.41],[404,494,26,.53]],1):
            row[5*t+2-t%2][3]=[body]
        path=[(396,468),(385,463),(378,459),(369,456),(363,451),(355,448),(349,445),
              (343,442),(339,439),(334,438),(328,436),(325,436),(321,435),(318,433),
              (313,432),(312,432),(309,432),(306,433),(303,433)]
        for i,(x,y) in enumerate(path,34):row[i][1]=[[x,y,.93]]
        cam=dict(lens=.00153366,ratio=.3932573)
        # The excerpt begins between the two clock observations.
        self.proof,=releases(self.frames,row,cam,[[-2.5,4033],[.5,4042]])

    def test_launch_is_estimated_and_stops_before_duel(self):
        fs=copy.deepcopy(self.frames)
        p=restart.proposal(fs,self.proof)
        restart.apply(fs,self.proof,p)
        self.assertTrue(all(f.get("review_phase")=="throw_in" for f in fs[1:7]))
        self.assertTrue(all(f["flight3d"]["uncertain"] and f["ball"][2]==6 for f in fs[6:11]))
        self.assertGreater(p["lift"]["after"][0],p["lift"]["flat"][0])
        self.assertEqual(fs[11],self.frames[11])
        self.assertEqual(restart.restore_and_check(json.loads(json.dumps(fs))),self.frames)

    def test_rejects_lost_foot_clock_radar_or_camera(self):
        for field in [dict(boots=self.proof["boots"][1:]),dict(clock=[[0,201],[18,225]])]:
            self.assertIsNone(restart.proposal(self.frames,dict(self.proof,**field)))
        for override in [dict(cut=True),dict(ball=[70,94,1]),dict(camera_pose=None)]:
            fs=copy.deepcopy(self.frames)
            fs[4].update(override)
            self.assertIsNone(restart.proposal(fs,self.proof))


class ShirtText(unittest.TestCase):
    def test_require_a_body_below_a_tiny_caption(self):
        from .scouting_small_text import patches
        frame=np.zeros((720,1280,3),np.uint8)
        frame[:,:,1]=122
        for x in range(510,542,4):frame[238:244,x:x+3]=220
        self.assertFalse(list(patches(frame,[],17)))
        self.assertFalse(list(patches(frame,[[500,240,40,.9]],17)))
        (item,_),=patches(frame,[[394,240,40,.9]],17)
        self.assertEqual((item["tick"],item["kind"],item["star"]),(17,"caption",False))
        self.assertAlmostEqual(item["x"],394,delta=2)
        frame[238:244,100:900]=225
        self.assertFalse(list(patches(frame,[[394,240,40,.9]],17)))

    def test_camera_pass_is_reserved_for_sparse_existing_readings(self):
        from .scouting_small_text import sparse
        meta=dict(frames=range(360))
        signals=dict(focus=[])
        self.assertTrue(sparse(meta,signals,dict(readings=[])))
        self.assertFalse(sparse(meta,signals,dict(readings=range(30))))
        signals["focus"]=[dict(exact=23,candidate=None)]*30
        self.assertFalse(sparse(meta,signals,dict(readings=[])))

    def test_reject_foreign_player_or_damaged_block(self):
        from unittest.mock import patch
        from . import scouting_small_text as text
        from .recovery_signals import encode,digest
        with tempfile.TemporaryDirectory() as work, patch.object(text,"lineup",return_value=[dict(uid=24)]):
            db=Path(work)/"test.sqlite"
            meta=dict(id=120,frames=range(360),vod="12345",fps=6,start=3600)
            spec=dict(signals="a"*64,reader="abc")
            dest=text.folder(db,meta,spec["signals"])/digest(spec)
            dest.mkdir(parents=True)
            (dest.parent/"active.txt").write_text(dest.name,encoding="ascii")
            label=dict(tick=6,x=202,y=150,exact=None,candidate=24,star=False,kind="caption",
                       tag="testname",q=0.,relative=-.24,margin=7.,conflict=False)
            def write_block():
                block=encode(dict(index=[dest.name,0,360],readings=[label]))
                raw=gzip.compress(block)
                (dest/"000000.json.gz").write_bytes(raw)
                (dest/"manifest.json").write_bytes(encode(dict(spec=spec,blocks={"0":sha256(raw).hexdigest()})))
            write_block()
            def load():return text.load(db,meta,dict(checksum="a"*64))
            self.assertEqual(load()["readings"],[label])
            (dest/"000000.json.gz").write_bytes(b"damaged")
            with self.assertRaises(ValueError):load()
            label["candidate"]=25
            write_block()
            with self.assertRaises(ValueError):load()


class ScoutingCounts(unittest.TestCase):
    def test_grade_only_records_do_not_lower_pass_or_tackle_averages(self):
        import sqlite3
        from contextlib import closing
        from .scouting_form import sample,reporting
        from .scouting_profiles import earlier
        with closing(sqlite3.connect(":memory:")) as c:
            c.executescript("""
                CREATE TABLE fixtures(match_id,home_team,away_team,home_slug,away_slug,home_score,
                    away_score,kickoff_utc,league_slug,status,is_forfeit);
                CREATE TABLE player_matches(match_id,season,vpg_user_id,username,team_name,team_slug,
                    position,position_group,match_rating,passes_made,tackles_made,shots,goals,assists,
                    saves,clean_sheet,red_card,team_gf,team_ga,is_forfeit);
            """)
            for mid,passes,tackles,grade in ((11,15,0,7.1),(12,0,0,7.2),(13,19,2,7.3),(14,0,0,0.)):
                c.execute("INSERT INTO fixtures VALUES(?,'A','B','a','b',1,1,?,'Elite','complete',0)",
                          (mid,f"2026-01-{mid} 18:00:00"))
                c.execute("""INSERT INTO player_matches VALUES(?,'S20',859,'Player','A','a','RM',
                          'WB',?,?,?,0,0,0,0,0,0,1,1,0)""",(mid,grade,passes,tackles))
            rows=sample(c)
            self.assertEqual(reporting(rows)["grade_only"],1)
            self.assertEqual(rows[1]["evidence"],"observed")
            self.assertEqual(rows[1]["values"],{})
            self.assertEqual(rows[0]["values"]["tackles"],0)
            self.assertFalse(rows[-1]["grade_only"])
            profile=dict(uid=859,position="RM",passes=0,tackles=0,rating=7.2)
            result=earlier(c,12,[profile],rows)[859]
            self.assertTrue(profile["reported"] and profile["grade_only"])
            self.assertIsNone(profile["passes"])
            self.assertEqual(result["role"],"WM")
            self.assertEqual(result["metrics"]["passes_made"]["mean"],15.)
            summary=earlier(c,14,[dict(uid=859,position="RM")],rows)[859]
            self.assertEqual(summary["reported"],3)
            self.assertEqual(summary["metrics"]["passes_made"],dict(median=17.,n=2,mean=17.))
            self.assertEqual(summary["metrics"]["tackles_made"]["mean"],1.)
