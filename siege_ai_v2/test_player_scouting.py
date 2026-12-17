"""Player evidence. Test the production joins, exclusions and score denominators."""
from collections import Counter
import copy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import numpy as np

from .lineups import FIELDS, counter, stage
from .scouting_benchmark import decisions, evaluate, score, summarize
from .scouting_contacts import project
from .scouting_context import scoreboard
from .scouting_details import contact, reading, bind_exchanges
from .scouting_observation import Evidence
from .scouting_pitch import Pitch
from .scouting_redirects import ground, joined, protect
from .scouting_roles import build, comparisons, describe, team_context, submissions
from .scouting_scout import marker


def appraisal(uid, n, value, role="CDM"):
    return ((uid, role), dict(metrics={"passes": dict(total=n*value, n=n)}))


class VPGReports(unittest.TestCase):
    def test_repeat_roles_require_two_distinct_games_and_same_action_text(self):
        from .scouting_profile_audit import by_role
        def game(mid,role,confirmed):
            events=[dict(group="control",outcome=result,proof={"textAt":text}) for result,text in
                    (("unclear",True),("teammate",confirmed),("opponent",False))]
            return dict(fixture=mid,players={"1":dict(role=role,detail=dict(actions=events))})
        videos={"1":game(1,"LM",True),"2":game(2,"RM",False),"3":game(3,"CM",True)}
        counts=by_role(videos)
        self.assertEqual(counts["total"]["repeat_resolved"],1)
        self.assertEqual(counts["groups"]["WM"]["repeat_on_frame"],1)
        self.assertEqual(counts["groups"]["WM"]["repeat_text_resolved"],0)
        self.assertEqual(counts["groups"]["CM"]["repeat_named"],0)
        videos["4"]=game(4,"LM",True)
        self.assertEqual(by_role(videos)["total"]["repeat_text_resolved"],1)

    def test_score_reading_without_finish_never_invents_a_player_or_replay(self):
        from .scouting_dossiers import score_links
        summary=dict(fixture=7,revision="x",vod="901",start=115,fps=6,score=[1,1])
        doc=dict(id=7,revision="x",vod="901",start=115,frames=[{}]*320,
                 scoreboard=[dict(i=150,display="1-0"),dict(i=269,display="1-1")],
                 tactics=dict(moments=[dict(kind="finish",id=0,at=133,read=150,scoring=0)]))
        self.assertEqual(score_links(summary,doc),[
            dict(read=150,score=[1,0],moment=0),dict(read=269,score=[1,1],moment=None)])
        self.assertIsNone(score_links(summary,dict(doc,revision="stale")))
        self.assertIsNone(score_links(summary,dict(doc,scoreboard=doc["scoreboard"][:1])))
        self.assertIsNone(score_links(summary,dict(doc,start=116)))
        for change in (dict(id=2),dict(person={"uid":99}),dict(scoring=1),dict(at=151),dict(read=140)):
            altered=dict(doc["tactics"]["moments"][0],**change)
            self.assertIsNone(score_links(summary,dict(doc,tactics=dict(moments=[altered]))))

    def test_exact_undo_preserves_archive_and_rejects_changed_inputs_or_bytes(self):
        from .scouting_refresh import restore_snapshot, input_key
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/"report"
            view,analysis,context,revision=("a"*64,"b"*64,"c"*64,"d"*64)
            key=input_key([analysis,view])
            saved=target/"history"/key
            saved.mkdir(parents=True)
            page=("const data="+json.dumps(dict(id=11,revision=revision))+";").encode()
            files={"index.html":page,"home.html":b"home","away.html":b"away"}
            for name,raw in files.items():
                (saved/name).write_bytes(raw)
            check=dict(key=key,fixture=11,analysis=analysis,context=context,revision=revision,
                       view=view,files={k:sha256(v).hexdigest() for k,v in files.items()})
            (saved/"refresh.json").write_text(json.dumps(check))
            stage=Path(temp)/"stage"
            self.assertEqual(restore_snapshot(target,stage,key,analysis,view,context,revision,11),check)
            self.assertEqual({p.name:p.read_bytes() for p in stage.iterdir()},files)
            with self.assertRaises(ValueError):
                restore_snapshot(target,stage,key,analysis,view,"changed",revision,11)
            (saved/"away.html").write_bytes(b"edited")
            with self.assertRaises(ValueError):
                restore_snapshot(target,stage,key,analysis,view,context,revision,11)

    def test_withdrawal_is_scoped_reversible_and_cannot_replay_a_stale_page(self):
        from .scouting_withdrawals import current, active, record
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"source.sqlite"
            src=db.parent/"scouting-evidence"/"11"
            src.mkdir(parents=True)
            (db.parent/"scouting-dossiers").mkdir()
            def page(key, hidden):
                summary=dict(fixture=11,revision="d"*64,schema=3,publication=False,
                             players={"17":dict(name="Example",withdrawn=hidden)})
                raw=json.dumps(summary).encode()
                (src/"insights.json").write_bytes(raw)
                (src/"index.html").write_bytes(b"page")
                files={"insights.json":sha256(raw).hexdigest(),"index.html":sha256(b"page").hexdigest()}
                (src/"refresh.json").write_text(json.dumps(dict(fixture=11,revision="d"*64,key=key,files=files)))
            original,changed="a"*64,"b"*64
            page(original,False)
            self.assertFalse(current(db,11,17)["refresh_needed"])
            with self.assertRaises(ValueError):
                record(db,11,18,original,0,True,"Scout","absent player")
            v=record(db,11,17,original,0,True,"Scout","ambiguous shirt")
            self.assertTrue(current(db,11,17)["refresh_needed"])
            self.assertEqual(active(db,11),[17])
            self.assertEqual(active(db,12),[])
            page(changed,True)
            for key,prior in ((original,v),(changed,0)):
                with self.assertRaises(ValueError):
                    record(db,11,17,key,prior,False,"Scout","stale")
            record(db,11,17,changed,v,False,"Scout","verified source")
            page(original,False)
            self.assertFalse(current(db,11,17)["refresh_needed"])
            self.assertFalse(active(db,11))
            self.assertFalse(db.exists())

    def test_quartile_requires_robust_individual_sample(self):
        def rank(values):
            roles = dict(appraisal(i, 7, i+1) for i in range(10))
            samples = [(dict(match_id=i,played=str(i),team={}),v) for i,v in enumerate(values)]
            current = describe(samples,"passes")
            roles[10,"CDM"] = dict(metrics={"passes":current})
            comparisons(roles)
            return current["rank"]
        self.assertNotIn("withoutOne",rank([16]*5))
        self.assertEqual(rank([12]*6)["stable"],"upper")
        self.assertEqual(rank([0]*6)["stable"],"lower")
        self.assertEqual(rank([5]*6)["withoutOne"],[45,45])
        spike=rank([5]*5+[42])
        self.assertEqual(spike["percentile"],100)
        self.assertNotIn("stable",spike)
        self.assertEqual(spike["withoutOne"],[45,100])

    def test_role_index_uses_other_appearances(self):
        roles={(0,"CDM"):dict(metrics={"grade":dict(total=62,n=8)}),
               (1,"CDM"):dict(metrics={"grade":dict(total=70,n=10)}),
               (2,"CDM"):dict(metrics={"grade":dict(total=80,n=10)}),
               (3,"CAM"):dict(metrics={"grade":dict(total=240,n=30)})}
        comparisons(roles)
        self.assertEqual(roles[0,"CDM"]["metrics"]["grade"]["index"],
                         dict(value=64.4,reports=20,baseline=7.5))
        self.assertNotIn("index",roles[1,"CDM"]["metrics"]["grade"])
        self.assertNotIn("index",roles[3,"CAM"]["metrics"]["grade"])

    def test_desktop_contract_missing_is_not_zero(self):
        from .scouting_profile_audit import desktop
        metric=dict(grade=dict(n=2,total=14.65),passes=dict(n=1,total=0))
        rec=dict(positions={"LB":2},metrics=metric)
        votes=[1,0,0,0,0,0,2]
        role=dict(role="FB",matches=2,apps=2,index=0,avg=7.33,passes=0,totals=[0]*7,valid=votes)
        header=dict(basis="linked fixtures",account=2,field_reports=votes,roles=[role])
        row=dict(primary_pos="FB",uid=2,total_apps=2,avg_rating=7.33,passes=0,saves=None,
                 shots=None,assists=None,tackles=None,goals=None,vpg_index=0,
                 stats_summary_json=json.dumps(header))
        desktop(row, rec)
        for field,value in (("tackles",0),("passes",None),("avg_rating",7.32),("uid",123)):
            with self.assertRaises(ValueError):
                desktop({**row,field:value},rec)

    def test_receiving_space_uses_the_same_unrounded_state_everywhere(self):
        from .scouting_press import attach
        from .scouting_tactics import pressure_notes
        for state, distance in (("near", 5.7), ("near", 6.0), ("space", 6.0)):
            initial = dict(state="tight", metres=2., nearest=11)
            end = dict(state=state, metres=distance, nearest=12)
            spells = [dict(index=0, eligible=True, first=2, last=3, slot=0,
                           pressure=initial, outcome="transfer"),
                      dict(index=1, eligible=False, measured_first=True, pressure=end)]
            pressure_notes(dict(spells=spells))
            e = dict(start=1, end=9, slot=0, target=1, kind="escape", focus=[(2, 4, 0, 0)])
            attach(e, spells[0], dict(result="transfer", target=1, received=7), spells)
            self.assertEqual(spells[0]["exit"] == "space", state == "space")
            for label in ("Receiver in space","Pressure to space"):
                self.assertEqual(label in e["tags"], state == "space")

    def test_partial_field_and_actual_zero(self):
        def sample(values):
            f = ("A", "S20", "2026-12-01", "Home", "Away", "home", "away", 3, 0)
            meta = dict(id=14, status="complete", home_name="Home", away_name="Away",
                        home_score=3, away_score=0, home_id=1, away_id=2)
            p = dict(match_id=14, user_id=31, team_id=1, username="Example", position="CDM",
                     **values)
            return stage(14, f, meta, [p])
        state, rows = sample(dict(match_rating=7.1, goals=0, tackles_made=3))
        self.assertEqual(state, "partial")
        p = dict(zip(FIELDS, rows[0], strict=True))
        self.assertEqual((p["passes_made"], p["goals"], p["tackles_made"]), (None, 0, 3))
        self.assertIsNone(sample({})[1][0][16])
        for bad in (-1, 2.45, True, 2**42, "unknown", float("nan")):
            self.assertEqual(sample(dict(assists=bad))[0], "invalid_data")
        self.assertEqual(counter(True, flag=True), 1)
        self.assertEqual(counter("6"), 6)

    def test_exclude_self_equal_weights_and_ties(self):
        roles = dict(appraisal(i, 5+i, 11 if i == 0 else 13 if i == 10 else 12) for i in range(11))
        roles.update((appraisal(15, 4, 99), appraisal(16, 20, 1, "CM")))
        comparisons(roles)
        self.assertEqual(roles[1, "CDM"]["metrics"]["passes"]["rank"], dict(percentile=50, peers=10))
        self.assertNotIn("rank", roles[15, "CDM"]["metrics"]["passes"])
        self.assertNotIn("rank", roles[16, "CM"]["metrics"]["passes"])

    def test_constant_reference_is_not_a_percentile(self):
        roles = dict(appraisal(i, 6, 12 if i else 15) for i in range(11))
        comparisons(roles)
        self.assertNotIn("rank", roles[0, "CDM"]["metrics"]["passes"])
        self.assertEqual(roles[1, "CDM"]["metrics"]["passes"]["rank"]["percentile"], 45)

    def test_change_in_volume_and_ambiguous_time(self):
        games = [(dict(match_id=i, played=str(i).zfill(2), team={}), i) for i in range(10, 0, -1)]
        stats = describe(games, "passes")
        self.assertEqual((stats["recent"], stats["previous"], stats["median"]), (8, 3, 5.5))
        self.assertEqual(stats["withoutOne"], [5., 6.])
        self.assertNotIn("recent", describe(games[:9], "passes"))
        games[4][0]["played"] = games[5][0]["played"]
        self.assertNotIn("recent", describe(games, "passes"))

    def test_team_unit_needs_a_full_denominator(self):
        team = [dict(uid=i, evidence="observed", role="CM" if i else "GK",
                     values=dict(passes=8, tackles=1, shots=0) if i else dict(passes=10))
                for i in range(11)]
        self.assertEqual(team_context(team)["totals"], dict(passes=90, tackles=10))
        self.assertNotIn("totals", team_context(team[:-1]))
        self.assertNotIn("totals", team_context([*team[1:], team[1]]))
        team[1]["values"]["passes"] = None
        self.assertEqual(team_context(team)["totals"], dict(tackles=10))
        team[1]["evidence"] = "score conflict"
        self.assertNotIn("totals", team_context(team, True))

    def test_grade_only_keeps_the_appearance(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        fixtures = {1: {}, 2: {}}
        rows = [dict(uid=9, role="WM", position="RM", evidence="observed",
                     match_id=i, played=str(i), match_rating=7.+i/10,
                     values={} if i==1 else {"passes":6, "shots":0}) for i in (1, 2)]
        roles = build(db, fixtures, [(p, 0) for p in rows], "2026-12-01T12:00Z")
        metrics = roles[9]["WM"]["metrics"]
        self.assertEqual((metrics["grade"]["n"], metrics["passes"]["n"]), (2,1))
        self.assertEqual(metrics["shots"]["mean"], 0)
        self.assertNotIn("tackles", metrics)
        self.assertEqual(fixtures[1]["lineup"][9], ["RM",7.1])

    def test_submission_is_not_inferred_from_action_fields(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE lineup_revisions(match_id,status,fingerprint,evidence_json,observed_utc)")
        meta = dict(id=7, status="complete", home_score=2, away_score=1, home_id=12, away_id=16,
                    home_slug="a", away_slug="b", home_reported=False, away_reported=True)
        payload = json.dumps(dict(meta=meta,players=[dict(user_id=99,team_id=12,match_id=7)]))
        db.execute("INSERT INTO lineup_revisions VALUES(7,'partial',?,?,'2026-12-01')",
                   [sha256(payload.encode()).hexdigest(),payload])
        fixture={7:dict(clubs=["a","b"],score=[2,1])}
        users={(7,0):[dict(uid=99)],(7,1):[]}
        self.assertEqual(submissions(db,fixture,users,"2026-12-02"),{(7,0):False})
        self.assertEqual(submissions(db,fixture,users,"2026-11-30"),{})
        users[7,0][0]["uid"]=100
        self.assertEqual(submissions(db,fixture,users,"2026-12-02"),{})

    def test_no_delayed_goal_leakage(self):
        events = [dict(i=100, display="0-1"), dict(i=202, display="1-1")]
        self.assertEqual(scoreboard(events,[1,1],1), [0,0])
        self.assertIsNone(scoreboard(events,[1,1],95))
        self.assertEqual(scoreboard(events,[1,1],100), [0,1])
        self.assertIsNone(scoreboard(events,[1,1],201))
        self.assertEqual(scoreboard(events,[1,1],220), [1,1])
        self.assertIsNone(scoreboard(events,[1,2],220))
        self.assertIsNone(scoreboard(events[::-1],[1,1],220))
        self.assertEqual(scoreboard([],[0,0],4), [0,0])


def game_frame():
    def block(z):
        return [[i, 25+i*14, 30+z*48, 4] for i in range(11)]
    return dict(live=True, cut=False, ball=[39.,30.,4], team=block(0), other=block(1))


def spelling(k, a, b):
    return dict(eligible=True, slot=k, first=a, last=b, measured_first=True,
                measured_last=True, grade="feet", segment=0, person=None)


class EvidenceLinkTests(unittest.TestCase):
    def setUp(self):
        self.frames = [game_frame() for i in range(16)]
        self.mapping = dict(orientation=0, intervals=[
            dict(uid=17,slot=1,start=1,end=6,ticks=[1,2,4,5]),
            dict(uid=24,slot=12,start=8,end=12,ticks=[8,9,10])])
        self.people=Evidence(self.frames,self.mapping,{17:0,24:1})
        self.pitch=Pitch(self.frames,dict(states=[[0,16,"moving"]]),[(0,16,k) for k in range(22)])
        self.pitch.sign[:]=1

    def test_link_must_include_a_real_reading(self):
        p=self.people.within(1,1,6)
        clue=reading(self.pitch,self.people,1,3,p)
        self.assertEqual((clue["offset"],clue["textAt"]),(-1,False))
        self.assertTrue(reading(self.pitch,self.people,1,5,p)["textAt"])
        self.people.disputes.add((6,1))
        self.assertIsNone(reading(self.pitch,self.people,1,7,p))
        self.people.disputes.clear()
        self.pitch.track[7,1]=99
        self.assertIsNone(reading(self.pitch,self.people,1,7,p))

    def test_colour_from_a_nickname_is_never_transcribed_text(self):
        marker=dict(uid=17,slot=1,start=1,end=6,ticks=[1,2,3],source="nickname")
        people=Evidence(self.frames,dict(orientation=0,palette=[marker]),{17:0})
        p=people.within(1,1,6)
        clue=reading(self.pitch,people,1,2,p)
        self.assertEqual(clue["cue"],"nickname_marker")
        self.assertFalse(clue["textAt"])

    def test_flight_needs_an_adjacent_control_and_same_track(self):
        from .scouting_details import flight_context, flight_links
        for tick,value in enumerate((1.1,1.9,2.1,1.8,1.0),5):
            self.frames[tick]["flight3d"]={"z":value}
        left=spelling(1,1,4)
        right=spelling(14,11,14)
        window=dict(start=5,end=10,first=1,apex=2.1,travel=8.6)
        event=dict(start=5,at=7,id=3,kind="flight",steps=[dict(label="Next control",at=11)])
        def run():
            return flight_links(self.pitch,[left,right],[window],[event])
        info=run()
        self.assertEqual(info[0]["beforeFlight"]["id"],info[1]["afterFlight"]["id"])
        self.assertEqual(info[0]["beforeFlight"]["peak"],7)
        self.assertIn("beforeFlight",flight_context(self.pitch,left,dict(at=1),info[0]))
        self.pitch.track[3,1]=-1
        # A returning player belongs to a fresh fragment after a gap.
        self.pitch.track[4:,1]=23
        self.assertEqual(flight_context(self.pitch,left,dict(at=1),info[0]),{})
        left["measured_last"]=False
        self.assertNotIn(0,run())
        right["measured_first"]=False
        self.assertEqual(run(),{})
        left["measured_last"]=right["measured_first"]=True
        event["at"]=6
        self.assertEqual(run(),{})
        event["at"]=7
        self.pitch.segment[8:]=1
        self.assertEqual(run(),{})

    def test_player_path_uses_a_fixed_carrier_and_never_bridges_an_identity_conflict(self):
        from .scouting_context import observed_path
        self.pitch.xy[1:11,1] = [[30+0.5*j, 30] for j in range(10)]
        self.pitch.xy[1,2] = [40.,30.]
        self.pitch.xy[10,2] = [70.,30.]
        def result():
            return observed_path(self.pitch,self.people,17,1,2,1)
        path=result()
        self.assertEqual((path["advance"],path["approach"]),(4.5,4.5))
        self.assertTrue(path["advanced"] and path["approached"])
        self.assertEqual(path["path"],[[31.5,30.],[33.,30.],[34.5,30.]])
        self.people.disputes.add((7,1))
        self.assertIsNone(result())
        self.people.disputes.clear()
        self.people.by_slot[1][8]=(77,"shirt")
        self.assertIsNone(result())
        del self.people.by_slot[1][8]
        self.pitch.direct[6,1]=False
        self.assertIsNone(result())
        self.pitch.direct[6,1]=True
        self.pitch.sign[6]=-1
        self.assertIsNone(result())
        self.assertIsNone(observed_path(self.pitch,self.people,17,1,2,14))

    def test_wrong_team_and_duplicate_slot_abstain(self):
        bad=dict(uid=33,slot=1,start=1,end=3,ticks=[1,2])
        self.mapping["intervals"].append(bad)
        forbidden=Evidence(self.frames,self.mapping,{17:0,24:1,33:1})
        self.assertEqual(forbidden.within(1,1,3)["uid"],17)
        disputed=Evidence(self.frames,self.mapping,{17:0,24:1,33:0})
        self.assertIsNone(disputed.within(1,1,6))

    def test_withdrawing_one_account_cannot_promote_another_name(self):
        from .scouting_withdrawals import suppress
        self.mapping["intervals"].append(dict(uid=33,slot=1,start=1,end=3,ticks=[1,2]))
        self.mapping["palette"]=[dict(uid=17,slot=1,start=4,end=6,ticks=[4,5],source="nickname")]
        self.mapping["broadcast"]=dict(windows=[dict(uid=17,slot=1,start=1,end=3,ticks=[1,2])])
        clubs={17:0,24:1,33:0}
        suppress(self.mapping,[17],clubs,len(self.frames))
        proof=Evidence(self.frames,self.mapping,clubs)
        self.assertIsNone(proof.within(1,1,6))
        self.assertEqual(proof.within(12,8,11)["uid"],24)
        self.assertFalse(proof.by_uid[17])
        self.assertFalse(proof.by_uid[33])
        self.assertEqual(self.mapping["withdrawn"],[17])
        self.assertEqual(self.mapping["broadcast"]["windows"],[])

    def test_both_ends_have_to_pass_independently(self):
        left,right=spelling(1,1,5),spelling(12,8,11)
        left["person"]=self.people.within(1,1,6)
        right["person"]=self.people.within(12,8,12)
        e=dict(i=0,source=1,target=12,release=5,received=8,result="change")
        control=dict(edges=[e],spells=[left,right])
        bind_exchanges(self.pitch,control,self.people)
        self.assertEqual(set(e["candidates"]),{"actor","receiver"})
        self.frames[8]["ball"][2]=2
        bind_exchanges(self.pitch,control,self.people)
        self.assertEqual(set(e["candidates"]),{"actor"})
        self.pitch.track[4:6,1]=-1
        self.assertIsNone(contact(self.pitch,self.people,left,5))

    def test_receipt_is_not_moved_to_the_later_release(self):
        spell=dict(spelling(1,1,5),pressure_phase="unknown")
        self.pitch.xy[5,1,0]+=7
        event=dict(id=5,kind="receipt",at=1,slot=1,focus=[[1,6,1,0]])
        e=dict(source=1,target=3,release=5,received=8,result="transfer",path={"forward":7})
        row=marker(self.pitch,spell,event,e)
        self.assertEqual(row["at"],1)
        self.assertAlmostEqual(row["releasePoint"][0]-row["point"][0],7,places=1)
        self.assertEqual(row["gain"],7)

class CameraRedirects(unittest.TestCase):
    def setUp(self):
        self.model = dict(lens=.0012,ratio=.46)
        self.pose = [52.5,34,.085]
        self.vertex = (52.5,34)
        self.frames = []
        self.trace = {}
        # Perfect 90-degree path with hidden source frames near the turn.
        for i in range(63):
            r=i-32
            if abs(r)<3:
                continue
            p=(52.5+min(0,r)*.42,34+max(0,r)*.48)
            self.trace[i]=(project(self.pose,self.model,p),None)
        for t in range(13):
            f=game_frame()
            f["camera_pose"]=self.pose
            f["team"][3]=[3,111,64,4]
            f["ball"]=[111,64,2 if t==6 else 4]
            self.frames.append(f)
        self.edge=dict(source=1,target=15,result="change",release=1,received=11,flight=0)

    def test_inverse_projection_and_real_measurements(self):
        xy=(60.2,46.6)
        np.testing.assert_allclose(ground(project(self.pose,self.model,xy),self.pose,self.model),xy)
        self.assertIsNone(joined({i:(i*.5,1) for i in range(20)},10))
        self.assertIsNone(joined({i:(i*.5,1) for i in range(8)},6))

    def test_hidden_deflection_withholds_direct_credit(self):
        e=protect(self.edge,self.frames,self.model,self.trace,{})
        self.assertEqual(e["result"],"unresolved")
        self.assertEqual((e["via"]["slot"],e["via"]["tick"]),(3,6))
        self.assertAlmostEqual(e["via"]["angle"],90,delta=2)
        self.assertNotIn("uid",e["via"])

    def test_never_use_a_cut_high_ball_ambiguous_player_or_name_alone(self):
        for kind in ("cut","flight","nearby","no camera","unstable","all estimated"):
            with self.subTest(kind=kind):
                fs=copy.deepcopy(self.frames)
                e=self.edge.copy()
                trace=self.trace
                if kind=="cut":fs[6]["cut"]=True
                if kind=="flight":e["flight"]=1.2
                if kind=="nearby":fs[6]["team"][4]=[4,111,64,4]
                if kind=="no camera":trace={}
                if kind=="unstable":fs[6]["track_dispute"]=[3]
                if kind=="all estimated":
                    for f in fs:f["team"][3][3]=2
                if kind in ("nearby","unstable"):
                    for f in fs:
                        if f is not fs[6]:f["team"][3][3]=2
                protect(e,fs,self.model,trace,{6:3,7:3,8:3})
                self.assertEqual(e["result"],"change")


def example_report():
    actor = dict(state="candidate",slot=3,uid=17,tick=5,direct=True,
                 offset=0,readings=2,first=4,last=5)
    receiver = dict(actor,slot=13,uid=24,tick=8,first=8,last=9)
    edge = dict(i=0,source=3,target=13,release=5,received=8,result="change",
                candidates=dict(actor=actor,receiver=receiver))
    spells=[dict(spelling(3,3,5),outcome="change"),spelling(13,8,11)]
    return dict(id=45,fps=6,revision="b"*64,frames=[{}]*12,
                players=[dict(uid=24,club="Away"),dict(uid=17,club="Home")],
                match=dict(home_team="Home",away_team="Away"),
                control=dict(publication=False,spells=spells,edges=[edge]),
                actions=dict(spells=[]),tactics=dict(publication=False,orientation=0))


class BenchmarkProduction(unittest.TestCase):
    def setUp(self):
        self.data=example_report()
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"45"/"history"/("a"*64)
        self.path.mkdir(parents=True)
        self.write()
        self.w=dict(fixture=45,start=1,end=10,revision=self.data["revision"],report="a"*64,
                    reviewers=["reviewer A","reviewer B"],observable=True,full_motion=True,
                    mint="away",adjudicated=True,changes=[dict(tick=8,team="home",actor=17,receiver=24)])
        self.labels=dict(windows=[self.w],tolerance_ticks=2)

    def write(self):
        page=("const data="+json.dumps(self.data)+";").encode()
        record=dict(fixture=45,key="a"*64,revision=self.data["revision"],
                    files={"index.html":sha256(page).hexdigest()})
        (self.path/"index.html").write_bytes(page)
        (self.path/"refresh.json").write_text(json.dumps(record))

    def test_current_edges_are_the_default(self):
        prediction=list(decisions(self.data))
        self.assertEqual(prediction,[dict(team="home",actor=17,receiver=24,tick=8,outcome="change")])
        self.assertEqual(list(decisions(self.data,"legacy")),[])
        combined=evaluate(self.labels,self.root)
        self.assertFalse(combined["publication"])
        result=combined["combined"]
        self.assertEqual(result["counts"]["pair_correct"],1)
        self.assertLess(result["rates"]["pair_precision"]["independent_trials_lower95"],.99)
        self.assertIsNone(result["rates"]["pair_precision"]["exploratory_fixture_p05"])

    def test_reference_orientation_cannot_assign_team_to_unknown_model(self):
        self.data["tactics"]["orientation"]=None
        self.data["control"]["edges"][0].pop("candidates")
        self.write()
        scored=evaluate(self.labels,self.root)["combined"]["counts"]
        self.assertEqual(scored["team_abstained"],1)
        self.assertEqual(scored["actor_abstained"],1)
        self.assertEqual(scored["matched"],1)

    def test_strata_charge_the_claimed_and_missed_roles_once(self):
        self.data["players"][1]["position"]="CDM"
        self.data["players"].append(dict(uid=81,position="LB",club="Home"))
        self.data["control"]["edges"][0]["candidates"]["actor"]["cue"]="nickname_marker"
        self.write()
        self.w["changes"]=[
            dict(team="home",tick=7,actor=17,receiver=24,difficulty="contest"),
            dict(team="home",tick=8,actor=81,receiver=24,difficulty="flight")]
        out=evaluate(self.labels,self.root)
        self.assertEqual(out["combined"]["counts"]["named_correct"],0)
        precision=out["attribution"]["precision"]
        recall=out["attribution"]["recall"]
        self.assertEqual(precision["listed_role"]["CDM"]["actor"]["numerator"],0)
        self.assertEqual(precision["cue"]["nickname_marker"]["actor"]["denominator"],1)
        self.assertEqual(recall["listed_role"]["LB"]["actor"]["value"],0)
        self.assertEqual(recall["difficulty"]["contest"]["exchange"]["value"],0)
        self.assertEqual(recall["difficulty"]["flight"]["exchange"]["value"],1)
        self.assertNotIn("difficulty",precision)
        self.w["changes"]=[]
        out=evaluate(self.labels,self.root)
        self.assertEqual(out["attribution"]["precision"]["team"]["Home"]["actor"]["value"],0)
        self.assertNotIn("recall",out["attribution"])

    def test_wrong_team_and_missing_receiver_are_different_errors(self):
        pred=[dict(team="away",tick=8,outcome="change",actor=17)]
        truth=[dict(team="home",tick=8,outcome="change",actor=17,receiver=24)]
        c=score(pred,truth,1)
        self.assertEqual((c["actor_correct"],c["named_correct"],c["receiver_abstained"]),(1,0,1))
        self.assertEqual(c["pair_claimed"],0)
        self.assertEqual(summarize({1:c})["rates"]["named_precision"]["value"],0)

    def test_wrong_identity_or_unsafe_endpoint_fails_closed(self):
        for change in (dict(slot=4),dict(uid=24),dict(tick=6),dict(offset=-1),dict(direct=False)):
            d=copy.deepcopy(self.data)
            d["control"]["edges"][0]["candidates"]["actor"].update(change)
            with self.assertRaises(ValueError):list(decisions(d))
        self.data["control"]["spells"][1]["segment"]=1
        with self.assertRaises(ValueError):list(decisions(self.data))

    def test_reject_stale_duplicate_overlapping_or_unreviewed(self):
        for change in (dict(revision="f"*64),dict(changes=self.w["changes"]*2),
                       dict(reviewers=["A"," a "]),dict(reviewers="AB"),dict(full_motion=False),
                       dict(changes=[dict(team="home",tick=8,receiver=17)]),
                       dict(changes=[dict(team="home",tick=8,actor=24)]),dict(end=13)):
            with self.assertRaises(ValueError):
                evaluate(dict(self.labels,windows=[dict(self.w,**change)]),self.root)
        with self.assertRaises(ValueError):
            evaluate(dict(self.labels,windows=[self.w,self.w]),self.root)
        with (self.path/"index.html").open("ab") as page:
            page.write(b"changed")
        with self.assertRaises(ValueError):evaluate(self.labels,self.root)

    def test_end_exclusive_and_unobservable_time(self):
        first=dict(self.w,end=8,changes=[])
        last=dict(self.w,start=8,end=12,observable=False)
        out=evaluate(dict(self.labels,windows=[first,last]),self.root)
        self.assertEqual(out["unobservable_ticks"],4)
        self.assertEqual(out["combined"]["counts"]["predicted"],0)
        self.assertIsNone(out["combined"]["rates"]["recall"]["value"])
