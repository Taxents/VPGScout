"""Cross-stage invariants for the offline Clubs reconstruction and reports."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import patch
import cv2
import numpy as np

from . import recovery_gameplay as gameplay
from . import recovery_white as white
from . import scouting_sources as sources
from . import scouting_structure as structure
from .scouting_actions import observation
from .scouting_capture import batches,feature,prepare
from .scouting_incidents import bind,links,before_window
from .scouting_report_cache import active_sources,chunks,hash_file
from .scouting_scout import profiles
from .recovery_engine import decide


def frame():
    return dict(live=True,cut=False,team=[[k,24+k*13,36,1] for k in range(11)],
                other=[[k,24+k*13,75,1] for k in range(11)],ball=[24,36,1])


class OpeningTests(unittest.TestCase):
    def setUp(self):
        self.item=dict(teams=["Mesmerize","EsportsMaracana"],estimate=2264,
                       length=4554,vod="123456")

    def test_acronyms(self):
        self.assertIn("PDR",sources.club_forms("Pandore eFoot"))
        self.assertIn("SVF",sources.club_forms("SV Fühlingen-Chorweiler"))
        self.assertIn("MZ",sources.club_forms("Mesmerize"))
        self.assertIn("ESM",sources.club_forms("EsportsMaracana"))
        self.assertIn("LRX",sources.club_forms("BTD eSports","LRX"))
        for club,tag in (("Siege","SG"),("Noir Nexo","NXO"),("Velocity X","VLX"),
                         ("VYRE Heritage","HTG")):
            self.assertIn(tag,sources.club_forms(club))
        shared=sources.match_tags(["Noir Nexo","Nexo Elite"])
        self.assertNotIn("NXO",shared[0]|shared[1])
        a,b=sources.match_tags(["Alpha FC","Alpha XI"])
        self.assertFalse(a&b)
        self.assertFalse((a|b)&{"FC","XI","ALP"})

    def test_recover_occluded_first_reading(self):
        requested=[]
        def sample(t):
            self.assertNotIn(t,requested)
            requested.append(t)
            if t==2534:return
            if 2505<=t<=2830:return (round((t-2500)*6.5),"MZ","ESM")
        vod,start,duration,tags=sources.discover(sample,self.item)
        self.assertEqual((vod,duration,tags),("123456",1020,["MZ","ESM"]))
        self.assertIn(2624,requested)
        self.assertLessEqual(start,2500)
        self.assertGreaterEqual(start,2430)

    def test_repeat_wrong_reversed_and_isolated_are_rejected(self):
        for sample in (lambda t:(100,"MZ","ESM"),
                       lambda t:((t-2350)*6,"FOO","BAR"),
                       lambda t:((t-2350)*6,"MZ","ESM") if t in (2354,2364) else None):
            with self.assertRaises(sources.TagsRequired):
                sources.discover(sample,self.item)
        # Reversed lobby invite order (Away on left) is valid in FC 27 Clubs.
        vod,start,duration,tags=sources.discover(lambda t:((t-2350)*6,"ESM","MZ"),self.item)
        self.assertEqual((vod,tags),("123456",["ESM","MZ"]))
        with self.assertRaises(sources.TagsRequired):sources.match_tags([],["AB","AB"])
        with self.assertRaises(sources.TagsRequired):sources.match_tags([],["éX","CD"])

    def test_fixed_window_stays_fixed(self):
        got=sources.discover(lambda t:((t-2500)*6,"MZ","ESM"),self.item,window=(2471,960))
        self.assertEqual(got,("123456",2471,960,["MZ","ESM"]))

    def test_kit_selection_full_name_validation_protects_against_backouts(self):
        # Custom unrelated 3-letter tags ("ZZZ", "QQQ") never match Pass 1/2.
        # First lobby at t=2400 backs out after 2 min (only valid 2460..2580).
        # Restarted lobby at t=2820 runs full match (2880..4100).
        def sample(t):
            if 2460 <= t <= 2580:
                return ((t - 2450) * 6, "ZZZ", "QQQ")
            if 2880 <= t <= 4100:
                return ((t - 2870) * 6, "ZZZ", "QQQ")
            return None
        def lobby(t):
            if 2370 <= t <= 2430 or 2790 <= t <= 2850:
                return "KIT SELECT  Mesmerize  vs  EsportsMaracana  READY"
            return ""
        vod, start, duration, tags = sources.discover(sample, self.item, read_lobby=lobby)
        self.assertEqual((vod, tags), ("123456", ["ZZZ", "QQQ"]))
        # Must lock onto the restarted match (~2855), NOT the backed-out 2460 lobby!
        self.assertGreaterEqual(start, 2800)
        self.assertGreaterEqual(duration, 480)
        # Unrelated lobby names must be rejected.
        with self.assertRaises(sources.TagsRequired):
            sources.discover(sample, self.item, read_lobby=lambda t: "Other Club vs Random FC")

    def test_follow_stoppage_time_only_on_a_consistent_clock(self):
        tags=("MZ","ESM")
        def late(t):
            if t==1027 or t>1078:return
            return 5190+5*(t-1003),*tags
        self.assertEqual(sources.automatic_duration(late,0,5000,tags),1099)
        self.assertEqual(sources.automatic_duration(late,0,1051,tags),1051)
        for read in (lambda t:(5200,*tags),lambda t:(5200+t,"ESM","MZ"),
                     lambda t:(5110,*tags) if t==1015 else None,
                     lambda t:(6100-t,*tags),lambda t:(t,*tags)):
            self.assertEqual(sources.automatic_duration(read,0,5000,tags),1020)
        self.assertEqual(sources.automatic_duration(late,0,960,tags),960)


def shapes(t):
    r=np.zeros((20,13),np.uint8)
    r[:,0]=np.arange(20)%10*15+23
    r[:10,1]=35+t%40
    r[10:,1]=85
    r[:10,3]=240
    r[10:,2]=226
    r[10:,7]=212
    r[:10,10:]=215
    r[10:,10:]=[115,125,225]
    return r


class WhiteTests(unittest.TestCase):
    def test_other_palettes_cannot_vote(self):
        r=shapes(1)
        self.assertIsNotNone(white.formation(white.screen(r)))
        self.assertEqual(white.screen(r).tolist(),r.tolist())
        r[:10,10:]=[128,125,219]
        self.assertIsNone(white.formation(white.screen(r)))
        with self.assertRaises(ValueError):white.screen(r.astype(np.int16))

    def test_live_changing_formation_required(self):
        rows=[shapes(t) for t in range(300)]
        self.assertEqual(white.validate(rows,[True]*300),300)
        with self.assertRaises(ValueError):white.validate(rows,[False]*300)
        with self.assertRaises(ValueError):white.validate([rows[0]]*300,[True]*300)
        with self.assertRaises(ValueError):white.validate(rows[:120],[True]*120)
        with self.assertRaises(ValueError):white.validate(rows,[True])

    def test_unique_match_and_disagreement(self):
        from .recovery_fusion import combine
        a=shapes(0)
        b=a.copy()
        b[0,2:4]=[242,0]
        res,stats=combine([a],[b],[True],set())
        self.assertEqual(len(res[0]),19)
        self.assertEqual(stats["contradictory"],1)
        self.assertEqual(stats["agree"],19)


class CaptureTests(unittest.TestCase):
    def test_equal_temporal_inputs(self):
        from .temporal_ball import features
        rng=np.random.default_rng(20261214)
        images=[rng.integers(0,256,(720,1280,3),np.uint8) for _ in range(3)]
        data=[prepare(i,im) for i,im in enumerate(images)]
        self.assertTrue(np.array_equal(feature(*data),features(*images)))
        self.assertIsNone(data[1][4])
        self.assertTrue(np.array_equal(data[0][4],cv2.resize(images[0],(960,540),interpolation=cv2.INTER_AREA)))

    def test_temporal_context_and_tail(self):
        with patch("siege_ai_v2.scouting_capture.prepare",side_effect=lambda t,im:t):
            with ThreadPoolExecutor(2) as pool:
                seen=[]
                with BytesIO(bytes(15*720*1280*3)) as stream:
                    for idx,items in batches(stream,0,15,2,13,pool,size=4):
                        self.assertEqual(set(items),set(range(max(idx[0]-3,0),min(idx[-1]+4,15))))
                        seen.extend(idx)
                self.assertEqual(seen,list(range(2,13)))
                with self.assertRaises(OSError):
                    list(batches(BytesIO(b""),0,1,0,1,pool))


class MeasurementTests(unittest.TestCase):
    def test_dead_unknown_air_and_contested_do_not_assign(self):
        self.assertEqual(observation(frame()),0)
        for key,value,expected in [("flight3d",{"z":2},"air"),("track_dispute",[0],"unknown"),
                ("ball",[24,36,7],"unknown"),("live",False,"dead"),("review_phase","penalty","dead"),
                ("supplemental_pose",True,"unknown")]:
            self.assertEqual(observation(dict(frame(),**{key:value})),expected)
        f=frame()
        f["team"][0][3]=7
        self.assertEqual(observation(f),"unknown")
        f=frame()
        f["other"][0][1:3]=[24,36]
        self.assertEqual(observation(f),"contested")

    def test_no_flat_air_prior(self):
        from .recovery_air import observed
        f=frame()
        f["ball"][2]=3
        self.assertIsNone(observed(f))
        f["reconstruction"]={"22":{"previous":[24,36,1]}}
        self.assertEqual(observed(f),observed(frame()))

    def test_time_bounds_and_panel_exclusion(self):
        self.assertEqual(gameplay.time_bounds([(8,100),(9,106),(13,130),(14,136)],60,72),[54,78,106,130])
        self.assertIsNone(gameplay.time_bounds([(9,106),(13,19)],60,72))
        self.assertIsNone(gameplay.time_bounds([(9,106),(13,106)],60,72))
        self.assertIsNone(gameplay.time_bounds([(9,106),(13,1000)],60,72))
        r=shapes(3)
        self.assertEqual(gameplay.continuous(1,{},[r,shapes(4)]),"radar")
        self.assertIsNone(gameplay.continuous(1,{},[r,r[:10]]))

    def test_release_gate(self):
        base=dict(players=dict(before=3000,after=3050),ball=dict(before=3200,after=3220),
                  all=dict(before=2900,after=2950),lost_live=0,
                  spatial=dict(players=dict(direct_before=9000,direct_after=8960)))
        final=dict(motion=dict(ball_jumps=0,player_jumps=0))
        self.assertEqual(decide(dict(paired=base,final=final)),"accepted")
        for field in ("all","players","ball"):
            changed=deepcopy(base)
            changed[field]["after"]=changed[field]["before"]-100
            self.assertNotEqual(decide(dict(paired=changed,final=final)),"accepted")
        self.assertNotEqual(decide(dict(paired=dict(base,lost_live=1),final=final)),"accepted")
        changed=deepcopy(base)
        changed["spatial"]["players"]["direct_after"]=7000
        self.assertNotEqual(decide(dict(paired=changed,final=final)),"accepted")
        for key in ("ball_jumps","player_jumps"):
            m=deepcopy(final)
            m["motion"][key]=1
            self.assertNotEqual(decide(dict(paired=base,final=m)),"accepted")


class ContextTests(unittest.TestCase):
    def test_missing_target_never_becomes_its_own_input(self):
        from .recovery_estimate import extract,features
        fs=[frame() for _ in range(24)]
        original=extract(fs)
        a,b,j=np.array([9,17]),np.array([13,13]),np.array([3,3])
        v,p,ok=features(original,a,b,j)
        self.assertTrue(ok.all())
        for t in range(10,17):
            fs[t]["team"][3][1:3]=[204,111]
        changed=features(extract(fs),a,b,j)
        for before,after in zip((v,p,ok),changed):
            np.testing.assert_array_equal(before,after)
        fs[13]["cut"]=True
        self.assertFalse(features(extract(fs),a,b,j)[2][0])
        fs[9]["track_dispute"]=[3]
        self.assertTrue(np.isnan(extract(fs)[0][9,3]).all())

    def test_context_does_not_promote_guesses_into_observations(self):
        from .recovery_estimate import extract
        f=frame()
        f["team"][0][3]=7
        f["team"][1][3]=2
        f["ball"][2]=2
        x=extract([f])[0]
        self.assertTrue(np.isnan(x[0,[0,1,22]]).all())
        self.assertTrue(np.isfinite(x[0,2:22]).all())

    def test_pressure_requires_consistent_motion_and_direction(self):
        from .scouting_press import geometry
        xy=np.zeros((4,22,2))
        xy[:,11,0]=[4.,3.5,2.5,2.]
        pitch=SimpleNamespace(xy=xy,direct=np.ones((4,22),bool),
                              sign_for=lambda t,s:1,connected=lambda a,b,k:True)
        p=geometry(pitch,3,0,11,2.,4.)
        self.assertEqual((p["relative"],p["trend"]),("ahead","closing"))
        self.assertNotIn("trend",geometry(pitch,3,0,11,2.,-4.))
        pitch.direct[1,0]=False
        self.assertNotIn("trend",geometry(pitch,3,0,11,2.,4.))
        pitch.connected=lambda a,b,k:False
        self.assertFalse(geometry(pitch,3,0,11,2.,4.))

    def test_role_assignment_ignores_slot_order(self):
        rng=np.random.default_rng(42)
        shape=np.column_stack([np.arange(10)*3.,np.arange(10)%3*8.])
        shape-=shape.mean(0)
        values=np.array([rng.permutation(shape,axis=0) for _ in range(12)])
        centre,errors=structure.fit(values)
        self.assertEqual(len(centre),10)
        self.assertTrue((errors<.0001).all())

    def test_sparse_and_occluded_shapes_stay_in_denominator(self):
        coords=np.array([[4,34]]+[[22+4*i,15+i*4] for i in range(10)]*2+[[83,34]],float)
        pitch=SimpleNamespace(oriented=lambda t,k:coords,sign_for=lambda t,k:1,
               direct=np.ones((50,22),bool),known=np.ones((50,22),bool),segment=np.ones(50,int))
        pitch.known[1,6]=False
        pitch.direct[15,2:6]=False
        pitch.direct[36,0]=False
        spells=[dict(first=t,slot=3,measured_first=True,eligible=True) for t in (1,2,15,28,36,47)]
        rows,n=structure.sample(pitch,spells,0,True)
        self.assertEqual(n,4)
        self.assertEqual([r["at"] for r in rows],[28,47])
        self.assertNotIn("width",structure.summarise(rows,n))
        coords[0]=[21,34]
        self.assertIsNone(structure.snapshot(pitch,28,0))

    def test_regain_and_receipt_share_one_control(self):
        pitch=SimpleNamespace(oriented=lambda t,side:np.zeros((22,2)),
            direct=np.ones((10,22),bool),connected=lambda a,b,k:True,
            continuous=lambda a,b:True,sign_for=lambda t,side:1)
        spell=dict(slot=0,first=2,last=5,start=2,measured_first=True,measured_last=True,
                   pressure_phase="at receipt")
        edge=dict(source=0,target=1,start=2,release=5,received=7,
                  result="transfer",path=dict(forward=8))
        control=dict(spells=[spell],edges=[edge])
        first=dict(slot=0,person=dict(uid=123,source="overhead"),spell=0,id=0,priority=4,
                   kind="regain",at=2,focus=[(2,6,0,0)])
        later=dict(first,id=1,kind="transfer",at=5)
        profile=profiles(pitch,control,[first,later])[123]
        self.assertEqual(profile["counts"]["controls"],1)
        self.assertEqual(profile["points"][0]["id"],1)
        self.assertEqual(profile["counts"]["advanced"],1)
        pitch.connected=lambda a,b,k:False
        self.assertEqual(profiles(pitch,control,[first,later])[123]["counts"]["unclear"],1)
        with self.assertRaises(ValueError):profiles(pitch,control,[dict(later,focus=[])])

    def test_goal_bound_to_one_score_and_one_window(self):
        fs=[frame() for _ in range(20)]
        result=dict(at=8,read=12,display="0-1",basis="tracked")
        data=dict(frames=fs,phases=dict(finishes=[result],
                  goals=[dict(crossing=8,display="0-1",read=12)]))
        self.assertEqual(bind(data,[dict(i=12,display="0-1")])[0]["club"],1)
        for i,score in [(11,"0-1"),(12,"1-0"),(12,"0-2")]:
            with self.assertRaises(ValueError):bind(data,[dict(i=i,display=score)])
        fs[3]["cut"]=True
        self.assertEqual(before_window(fs,8),3)
        prior=dict(id=7,kind="transfer",start=1,slot=5)
        goal=dict(id=12,kind="goal",start=3,slot=None,earlier=("transfer",1,5))
        links([prior,goal])
        self.assertEqual((prior["later_goal"],goal["related"]),(12,7))


class BoundFilesTests(unittest.TestCase):
    def test_damaged_and_extra_files(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            p=folder/"000000.json.gz"
            p.write_bytes(b"first")
            manifest=dict(blocks={"0":hash_file(p)})
            chunks(folder,manifest,360)
            p.write_bytes(b"later")
            with self.assertRaises(ValueError):chunks(folder,manifest,360)
            manifest["blocks"]={"0":hash_file(p),"360":hash_file(p)}
            with self.assertRaises(ValueError):chunks(folder,manifest,360)

    def test_active_replay_supersedes_trial_and_duplicate_fails(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            trial=folder/"trials"/"original"
            trial.mkdir(parents=True)
            (trial/"manifest.json").write_text(json.dumps(dict(fixture=1)))
            db=folder/"data.db"
            self.assertEqual(active_sources(db,trial.parent),[trial])
            revision="c"*64
            for index,name in enumerate(("scouting-reconstructions","scouting-intake")):
                root=folder/name/"1"
                target=root/revision
                target.mkdir(parents=True)
                (target/"manifest.json").write_text(json.dumps(dict(fixture=1,revision=revision)))
                (root/"active.txt").write_text(revision)
                if index==0:self.assertEqual(active_sources(db,trial.parent),[target])
            with self.assertRaises(ValueError):active_sources(db,trial.parent)
            (root/"active.txt").write_text("../1")
            with self.assertRaises(ValueError):active_sources(db,trial.parent)
