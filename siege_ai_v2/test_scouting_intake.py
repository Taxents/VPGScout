import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from .scouting_intake import check,load,digest,source_key,register
from .solo_radar import temporal_selection,select
from .scouting_lobby import evidence


def spec():
    return dict(mid=1,vod="123",start=80,duration=480,tags=["ABC","DEF"],teams=["Alpha","Delta"],
                expected=[0,1],fps=6,lineup=[[9,"Delta"]])


def coverage():
    return dict(verified=True,scoreboard=["ABC","DEF"],clock_reset=False,clock_complete=True,
                last_score="0-1",score_changes=[dict(timestamp_s=55,team="AWAY",score="0-1")])


def row(t):
    x=np.zeros((18,13),dtype=np.uint8)
    x[:9,2]=235
    x[9:,3]=230
    x[:,0]=np.arange(18)*9+14+t
    x[:,1]=64
    x[:,10:]=[100,100,150]
    x[-3:,12]=115
    return x


class IntakeTests(unittest.TestCase):
    def test_supplemental_pose_is_display_only(self):
        from .scouting_actions import observation
        from .scouting_links import associate
        f=dict(live=True,supplemental_pose=True,camera_pose=True,ball=[55,55,1])
        self.assertEqual(observation(f),"unknown")
        self.assertIsNone(associate(f,None,None,None))

    def test_pose_requires_two_neighbours_and_no_cuts(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from . import scouting_pose
        scene=SimpleNamespace(live=[True]*3,cuts=set())
        fit=(.15,np.zeros(2),9,.4)
        poses={0:fit,2:fit}
        with patch.object(scouting_pose,"propose",return_value=fit):
            self.assertEqual(set(scouting_pose.recover(scene,None,poses)),{1})
            self.assertEqual(set(poses),{0,2})
            for cut in (1,2):
                scene.cuts={cut}
                self.assertFalse(scouting_pose.recover(scene,None,poses))
            scene.cuts=set()
            scene.live[0]=False
            self.assertFalse(scouting_pose.recover(scene,None,{2:fit}))
            self.assertFalse(scouting_pose.recover(scene,None,{0:fit,2:(.17,*fit[1:])}))

    def test_one_vote_per_image(self):
        from .scouting_nameplates import consensus
        table={"alpha":1,"bravo":2,"charlie":1}
        self.assertEqual(consensus([("Alpha",.81),("Charlie",.84)],table),("Charlie",.84))
        for items in ([("Alpha",.85),("Bravo",.80)],[("Alpha",.79),("alph4",.98)]):
            self.assertEqual(consensus(items,table),("",0.))

    def test_reuse_requires_matching_live_mask_and_reader(self):
        from .scouting_pipeline import cached_names,reuse_observations
        from .scouting_name_scan import reader_version
        from .scouting_links import blocks
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp)
            root=data/"scouting-intake"
            meta=dict(id=1,vod="123",start=1,fps=6,source_screen={},frames=[dict(live=True)],
                      scouting_provenance=dict(camera_blocks=["a"],capture="b"))
            raw=json.dumps(meta).encode()
            import hashlib
            old=hashlib.sha256(raw).hexdigest()
            prior=root/"source"/old
            prior.mkdir(parents=True)
            (prior/"timeline.json").write_bytes(raw)
            pointer=data/"scouting-evidence"/"1"/"refresh.json"
            pointer.parent.mkdir(parents=True)
            pointer.write_text(json.dumps(dict(revision=old)))
            folder=root/"scouting-observations"/old
            active=folder/("c"*64)
            active.mkdir(parents=True)
            (folder/"active.txt").write_text(active.name)
            item=dict(spec=dict(revision=old,fixture=1,first=0,end=1,reader=active.name),hits=[])
            target=active/"000000.json"
            target.write_text(json.dumps(item))
            self.assertFalse(cached_names(prior,meta,old))
            item["spec"]["version"]=reader_version()
            target.write_text(json.dumps(item))
            new="a"*64
            source=prior.parent/new
            self.assertFalse(reuse_observations(data,source,dict(meta,frames=[dict(live=False)]),new))
            self.assertEqual(reuse_observations(data,source,meta,new),1)
            self.assertTrue(cached_names(source,meta,new))
            self.assertEqual(json.loads(blocks(source,new)[0].read_bytes())["derived_from"]["revision"],old)

    def test_shared_decode_rejects_missing_half_block(self):
        import gzip,sqlite3
        from unittest.mock import patch
        from contextlib import ExitStack,closing
        from . import scouting_name_scan as scan,scouting_controller_scan as marks
        with tempfile.TemporaryDirectory() as tmp,ExitStack() as stack:
            root=Path(tmp)
            source=root/"archive"/"revision"
            camera=source/"measurements"
            camera.mkdir(parents=True)
            db=root/"lineup.sqlite"
            with closing(sqlite3.connect(db)) as c:
                c.execute("CREATE TABLE fixtures(match_id,home_team,away_team)")
                c.execute("INSERT INTO fixtures VALUES(1,'A','B')")
                c.commit()
            meta=dict(id=1,vod="123",fps=6,start=10,persistent_slots=True,frames=[dict(live=True)]*720)
            (source/"timeline.json").write_text(json.dumps(meta))
            rev=digest(source/"timeline.json")
            (source/"manifest.json").write_text(json.dumps(dict(revision=rev)))
            (camera/"source.json").write_text(json.dumps(dict(vod="123",start=10,hz=30,count=3600,version=1)))
            for start in [0,1800]:
                (camera/f"{start:06d}.json.gz").write_bytes(gzip.compress(json.dumps([[]]*1800).encode()))
            for attr,val in dict(guard=None,install=None,lookup={},lookup_table={},roster=[{}]*22,
                                 resolve_twitch_hls_url=("test",720)).items():
                stack.enter_context(patch.object(scan,attr,return_value=val))
            stack.enter_context(patch("rapidocr_onnxruntime.RapidOCR"))
            stack.enter_context(patch.object(scan,"source_frames",side_effect=lambda u,s,n:range(n)))
            stack.enter_context(patch.object(scan,"read",side_effect=lambda frames,*args:list(frames) and []))
            stack.enter_context(patch.object(marks,"frame_marks",side_effect=lambda rows,i,t,f:[[t,i]]))
            scan.run(source,db,combined=True)
            folder=root/"scouting-controllers"/rev
            for t in (0,360):
                path=folder/f"{t:06d}.json"
                self.assertEqual(json.loads(path.read_bytes())["marks"],[[t+i,i] for i in range(360)])
                path.unlink()
            for t in (180,360):
                (root/"scouting-observations"/rev/f"{t:06d}.json").unlink()
            scan.run(source,db,combined=True)
            self.assertFalse(list(folder.glob("*.json")))

    def test_motion_requires_both_sides_and_no_cuts(self):
        rows=[row(t) for t in range(3)]
        self.assertEqual(len(select(rows[1])[1]),6)
        selected=list(temporal_selection(rows,[True]*3,[]))
        self.assertEqual([len(x[1]) for x in selected],[6,9,6])
        for cuts in ([1],[2]):
            self.assertEqual(len(list(temporal_selection(rows,[True]*3,cuts))[1][1]),6)
        self.assertEqual(len(list(temporal_selection(rows,[True,True,False],[]))[1][1]),6)
        rows[0][-1,0]=rows[0][-2,0]
        self.assertEqual(len(list(temporal_selection(rows,[True]*3,[]))[1][1]),7)

    def test_screen_refuses_wrong_or_partial_source(self):
        c=coverage()
        s=spec()
        self.assertEqual(check(s,c,2880)["mid"],1)
        for changes in (dict(verified=False),dict(scoreboard=["DEF","ABC"]),dict(clock_reset=True),
                        dict(last_score="1-0"),dict(score_changes=[]),dict(clock_complete=False)):
            with self.assertRaises(ValueError):
                check(s,dict(c,**changes),2880)
        with self.assertRaises(ValueError):
            check(s,c,2879)
        for vod in ("", "0", "7/../2","１"):
            with self.assertRaises(ValueError):
                register(None,1,vod,80,480,["ABC","DEF"])

    def test_fixture_scoped_lobby(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"scouting-intake"
            s=spec()
            folder=root/source_key(s)
            folder.mkdir(parents=True)
            card=dict(side=1,slots=[dict(uid=9,role="CB",exact_reads=2,exact_times=[2,4])])
            (folder/"lobby.json").write_text(json.dumps(dict(spec=s,lobby=card,offset=90)))
            meta=dict(id=1,vod="123",start=80,source_screen=s)
            match=dict(home_team="Alpha",away_team="Delta")
            players=[dict(uid=9,club="Delta")]
            self.assertIn(9,evidence(meta,players,match,root))
            self.assertFalse(evidence(dict(meta,source_screen=dict(s,mid=2)),players,match,root))
            with self.assertRaises(ValueError):
                evidence(meta,[dict(uid=10,club="Delta")],match,root)

    def test_radar_archive_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            s=spec()
            raw=check(s,coverage(),2880)
            radar=path/"radar.npz"
            np.savez_compressed(radar,live=np.ones(2880,dtype=bool),cuts=[0,2880],
                                primary=np.zeros((0,13)),primary_offsets=np.zeros(2881,dtype=int))
            raw["checksum"]=digest(radar)
            (path/"source.json").write_text(json.dumps(raw))
            self.assertEqual(len(load(s,path)[3]),2880)
            with self.assertRaises(ValueError):
                load(dict(s,start=10),path)
            radar.write_bytes(b"partial")
            with self.assertRaises(ValueError):
                load(s,path)
