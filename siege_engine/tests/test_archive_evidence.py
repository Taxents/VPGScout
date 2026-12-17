"""Archive promotion checks use synthetic source-time and camera records only."""
from pathlib import Path
import gzip
import hashlib
import json
import tempfile
import unittest

import numpy as np

from siege_engine.scouting import archive_exposure as ar
from siege_engine.scouting.attribution import Attribution, Cue, keeper_cues, report_cues
from siege_engine.tracking.timeline import CAMERA, CUT, ESTIMATE, LIVE, STOP, Timeline


class SourceBindingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "scouting-evidence" / "7"
        self.folder.mkdir(parents=True)
        self.ctx = dict(mid=7, teams=("A", "B"), roster=[
            (uid, f"account-{uid}", "A" if uid < 12 else "B", "slug", "CB", uid, "shape")
            for uid in range(1, 23)])
        self.data = dict(id=7, vod="99999", start=3245, fps=6, frames=[{}] * 12,
                         nameplates=dict(text_diagnostic={}, complete=True))
        self.source = dict(fixture=7, vod="99999", start=3245, fps=6, count=12)
        self.spec = dict(source=self.source, lineup=ar._digest(ar._roster(self.ctx)), schema=1, table="t")
        self.base = self.folder.parent.parent / "scouting-signals" / ar._digest(self.source)
        self.key = ar._digest(self.spec)
        self.block = dict(index=[self.key, 0, 12], marks=[[1, 0, 6, .9, 500, 140]],
                          focus=[dict(tick=1, x=500, y=130, exact=1, candidate=1, conflict=False, q=.91)])
        self.write()

    def write(self):
        self.raw = self.base / self.key
        self.raw.mkdir(parents=True, exist_ok=True)
        (self.base / "active.txt").write_text(self.key, encoding="ascii")
        blob = gzip.compress(json.dumps(self.block).encode())
        (self.raw / "000000.json.gz").write_bytes(blob)
        manifest = dict(spec=self.spec, blocks={"0": hashlib.sha256(blob).hexdigest()})
        (self.raw / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.data["nameplates"]["text_diagnostic"]["source"] = ar._digest(manifest)

    def test_numeric_only_recovery_requires_all_digests_and_the_original_clock(self):
        found, provenance = ar._hits(self.folder, self.ctx, self.data)
        self.assertEqual(len(found), 1)
        self.assertNotIn("tag", found[0])
        self.assertIsNone(provenance["platform"])
        altered = {**self.ctx, "roster": self.ctx["roster"][1:]}
        with self.assertRaises(ValueError):
            ar._hits(self.folder, altered, self.data)
        with self.assertRaises((ValueError, FileNotFoundError)):
            ar._hits(self.folder, self.ctx, {**self.data, "start": 3333})
        (self.raw / "000000.json.gz").write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            ar._hits(self.folder, self.ctx, self.data)

    def test_malformed_impossible_or_wrong_roster_hits_are_rejected(self):
        for key, value in (("tick", 12), ("y", 700), ("exact", 44), ("q", .79), ("conflict", 0)):
            original = self.block["focus"][0][key]
            self.block["focus"][0][key] = value
            self.write()
            with self.assertRaises(ValueError):
                ar._hits(self.folder, self.ctx, self.data)
            self.block["focus"][0][key] = original

    def test_repeated_confirmation_on_one_image_is_one_witness(self):
        self.block["focus"] *= 3
        self.write()
        hits, _ = ar._hits(self.folder, self.ctx, self.data)
        self.assertEqual(len(hits), 3)
        self.assertEqual(len({h["tick"] for h in hits}), 1)

    def test_platform_requires_the_original_visibility_map_and_cross_reference(self):
        src = self.data["nameplates"]["text_diagnostic"]["source"]
        self.data["nameplates"]["caption_measurements"] = 1
        version = "d" * 64
        panel = dict(version=version, source=self.source, rows=[dict(t=t) for t in range(12)])
        raw = json.dumps(panel, separators=(",", ":"), sort_keys=True).encode()
        key = hashlib.sha256(raw).hexdigest()
        board = self.base.parent.parent / "scouting-instruments" / self.base.name / version
        board.mkdir(parents=True)
        (board / "active.txt").write_text(key, encoding="ascii")
        board_path = board / (key + ".json.gz")
        board_path.write_bytes(gzip.compress(raw))
        folder = self.base / "labels" / src
        spec = dict(signals=src, table="t", board=key)
        key = ar._digest(spec)
        p = folder / key
        p.mkdir(parents=True)
        (folder / "active.txt").write_text(key, encoding="ascii")

        def save(x):
            reading = dict(self.block["focus"][0], kind="platform", colour=6, x=x)
            blob = gzip.compress(json.dumps(dict(index=[key,0,12], readings=[reading])).encode())
            (p / "000000.json.gz").write_bytes(blob)
            manifest = dict(spec=spec, blocks={"0": hashlib.sha256(blob).hexdigest()})
            (p / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        save(500)
        rows, proof = ar._hits(self.folder, self.ctx, self.data)
        self.assertEqual(len(rows), 2)
        self.assertIsNotNone(proof["platform"])
        save(505)
        with self.assertRaises(ValueError):
            ar._hits(self.folder, self.ctx, self.data)
        save(500)
        board_path.write_bytes(gzip.compress(b"{}"))
        with self.assertRaises(ValueError):
            ar._hits(self.folder, self.ctx, self.data)


def sample_track(n=24):
    track = Timeline.empty(7, np.arange(n), (1, 6), clock="legacy_grid", vod="99999", start_us=3245000000)
    track.flags[:] = LIVE
    track.xy[:, :22, 0] = np.arange(22) * 4 + 8
    track.xy[:, :22, 1] = 34
    track.source[:, :22] = CAMERA
    track.camera[:] = [52.5, 34, .1, 0, .0002, .8]
    screen = np.zeros((n, 22, 2), np.float32)
    screen[:, :, 0] = np.arange(22) * 40 + 60
    screen[:, :, 1] = 270
    return track, (screen, np.full((n, 22), 20.), np.ones(n, bool))


class ExposureTests(unittest.TestCase):
    def setUp(self):
        self.track, self.screen = sample_track()
        self.roster = {1:dict(side=0,role="ST"), 2:dict(side=0,role="CM"), 3:dict(side=1,role="CB")}
        self.raw = [dict(tick=t,x=60,y=215,exact=1,candidate=1,conflict=False,q=.92) for t in (2,4,6)]

    def clips(self, raw=None, existing=(), blocked=()):
        g, pts = ar._isolated(self.track, self.screen, raw or self.raw, self.roster, blocked)
        return list(ar._bracket(self.track, g, pts, existing))

    def test_repeated_badges_are_bracketed_secondary_cues_only(self):
        cues = self.clips()
        self.assertEqual([c.tick for c in cues], [2,4,6])
        identity = Attribution(self.track, self.roster, cues, allow_keeper=False)
        self.assertEqual(set(identity.credits), {(t,0) for t in range(2,7)})
        self.assertTrue(all(c.tier == 2 for c in identity.credits.values()))
        self.assertFalse(self.clips(self.raw[:2] * 5))
        self.assertFalse(self.clips([dict(h, exact=None) for h in self.raw]))
        self.assertFalse(self.clips([dict(h, conflict=True) for h in self.raw]))
        self.assertFalse(self.clips([dict(h, exact=3, candidate=3) for h in self.raw]))
        self.assertFalse(self.clips([dict(h, exact=1, candidate=2) for h in self.raw]))
        self.assertFalse(self.clips([dict(h, x=h["x"]+24) for h in self.raw]))
        self.assertFalse(self.clips([*self.raw,dict(self.raw[0], exact=2, candidate=2)]))
        self.assertFalse(self.clips([*self.raw,dict(self.raw[0], x=100)]))

    def test_competing_body_or_name_and_unsupported_ticks_cut_each_interval(self):
        self.assertFalse(self.clips(existing=[Cue(0,2,3,"handle")]))
        self.assertFalse(self.clips(existing=[Cue(1,1,3,"handle")]))
        self.assertFalse(self.clips(blocked={(4,0)}))
        self.track.xy[3,1] = self.track.xy[3,0] + (1.3,0)
        self.assertFalse(self.clips())
        self.track, self.screen = sample_track()
        self.track.source[4,0] = ESTIMATE
        self.assertFalse(self.clips())
        self.track.source[4,0] = CAMERA
        self.track.source[3,0] = ESTIMATE
        self.assertFalse(self.clips())
        self.track.source[3,0] = CAMERA
        self.track.flags[5] |= CUT
        self.assertFalse(self.clips())
        self.track.flags[5] = LIVE
        self.track.disputes[4] = 1
        self.assertFalse(self.clips())
        self.track.disputes[4] = 0
        self.screen[0][4,1] = (65,270)
        self.assertFalse(self.clips())

    def test_source_pose_is_inverted_before_camera_refinement(self):
        from siege_ai_v2.scouting_contacts import body_pixels
        frame = dict(live=True,camera_pose=[115,60,.075,.3],transform=[.08,[110,60]])
        for offset, name in ((0,"team"),(11,"other")):
            frame[name] = [[offset+j,85+j*2,74,CAMERA] for j in range(11)]
        data = dict(id=7,vod="99999",start=3245,frames=[frame]*24,projection_model=dict(lens=.0002,ratio=.8))
        xy, _, good = ar._screen(self.track,data,[3,7])
        self.assertEqual(np.flatnonzero(good).tolist(), [3,7])
        np.testing.assert_allclose(xy[3], body_pixels(frame, data["projection_model"]), rtol=1e-5)
        self.assertTrue(np.isnan(xy[1]).all())
        with self.assertRaises(ValueError):
            ar._screen(self.track, dict(data, vod="88888"), [3,7])

    def test_derivative_event_summaries_do_not_promote_controllers(self):
        fake = dict(uid=1,n=3,first=2,last=7,source="handle")
        summary = dict(players={"1":dict(focus=dict(events=[[1,1,1,0,9,1,1,"nickname_marker",0]]))})
        data = dict(control=dict(spells=[dict(slot=0,person=fake)]), nameplates={})
        self.assertEqual(list(report_cues(summary,data)), [])
        row = dict(uid=1,slot=0,ticks=[2,5,7],start=2,end=8,source="nickname",
                   training=8,checks=3,colour=6)
        name = data["nameplates"]
        name.update(palette=[row],palette_tests={"6":dict(uid=1,agreed=3,disagreed=0)})
        cues = list(report_cues(summary,data))
        self.assertEqual([c.tick for c in cues], [2,5,7])
        self.assertTrue(all(not c.direct for c in cues))
        name["palette_tests"]["6"]["disagreed"]=1
        self.assertEqual(list(report_cues(summary,data)), [])
        name["palette_tests"]["6"]["disagreed"]=0
        row["checks"]=2
        self.assertEqual(list(report_cues(summary,data)), [])

    def test_actual_direct_text_preserved_while_mixed_frames_remain_secondary(self):
        row = dict(uid=1,slot=0,ticks=[2,5,7],start=2,end=8,source="mixed",exact_ticks=2)
        data = dict(nameplates=dict(text_windows=[row]))
        self.assertTrue(all(not c.direct for c in report_cues({},data)))
        row.update(source="handle", exact_ticks=3)
        cues = list(report_cues({},data))
        self.assertTrue(all(c.direct and c.kind=="handle" for c in cues))
        data["nameplates"]["intervals"]=[dict(row)]
        self.assertEqual(len(list(report_cues({},data))),3)
        data["nameplates"]["blocked_ticks"]=[[0,[2]]]
        self.assertEqual([c.tick for c in report_cues({},data)],[5,7])
        self.assertEqual(list(report_cues(dict(players={"1":dict(withdrawn=True)}),data)),[])
        data["nameplates"]["intervals"]=[dict(row,slot=1)]
        self.assertEqual(list(report_cues({},data)),[])

    def test_stoppages_disputes_and_outside_samples_do_not_anchor_accounts(self):
        row = dict(uid=1,slot=0,ticks=[2,5,7,9,11,12,15],start=2,end=16)
        frames = [dict(live=True) for _ in range(13)]
        frames[2]["live"]=False
        frames[5]["supplemental_pose"]=True
        frames[7]["track_dispute"]=[0]
        frames[9]["stop"]=True
        data = dict(nameplates=dict(intervals=[row]),frames=frames)
        self.assertEqual([c.tick for c in report_cues({},data)],[11,12])

    def test_controller_leads_require_held_out_colour_checks_and_local_handles(self):
        track, _ = sample_track(810)
        groups = ar.tracklets(track)
        local = [Cue(0,1,t,"handle") for t in (698,699)]
        lead = dict(slot=0,uid=1,start=700,end=704,ticks=[700,701,702,703],
                    training=[20,22,150,209,211],colour=6)
        name = dict(complete=True,controller_leads=[lead],comparison={"1":dict(agreed=3)})
        def points():
            return list(ar._leads(track, {"nameplates":name}, groups, self.roster, local))
        self.assertEqual(len(points()),4)
        self.assertTrue(all(c.kind=="verified_marker" and not c.direct for c in points()))
        name["comparison"]["1"]["disagreed"]=1
        self.assertFalse(points())
        name["comparison"]["1"]["disagreed"]=0
        lead["training"].append(683)
        self.assertFalse(points())
        lead["training"].pop()
        name["controller_leads"].append(dict(lead,uid=2))
        self.assertFalse(points())
        name["controller_leads"].pop()
        self.roster[1]["role"]="GK"
        self.assertFalse(points())
        self.roster[1]["role"]="ST"
        groups[702:,0]+=22
        self.assertFalse(points())
        groups[702:,0]-=22
        local.pop()
        self.assertFalse(points())

    def test_archived_marker_endpoints_never_extend_beyond_observations(self):
        for kind in ("calibrated","nickname_marker","broadcast","controller"):
            markers = [Cue(0,1,t,kind,.80,False) for t in (3,6,9,16)]
            identity = Attribution(self.track,self.roster,markers,allow_keeper=False)
            accepted = {t for t,j in identity.credits}
            self.assertEqual(accepted, (set(range(3,10)) | {16})
                             if kind in ("calibrated","nickname_marker") else {3,6,9,16})
            self.assertTrue(all(c.tier==2 for c in identity.credits.values()))
            self.assertFalse(Attribution(self.track,{1:dict(side=0,role="GK")},markers,
                                         allow_keeper=False).credits)
        self.track.source[4,0] = ESTIMATE
        markers = [Cue(0,1,t,"calibrated",.80,False) for t in (3,6)]
        self.assertEqual(set(Attribution(self.track,self.roster,markers,allow_keeper=False).credits),
                         {(3,0),(6,0)})

    def test_single_handle_cannot_upgrade_a_mixed_legacy_read_to_a_highlight(self):
        cues = [Cue(0,1,2,"mixed",.95,False),Cue(0,1,7,"handle",.97,True)]
        identity = Attribution(self.track,self.roster,cues,allow_keeper=False)
        self.assertEqual(identity.at(7,0).tier,2)

    def test_motion_is_preserved_when_loss_of_feet_or_stoppage_breaks_name_continuity(self):
        readings = [Cue(0,1,t,"handle") for t in (2,4)]
        for stop in (True,False):
            track, _ = sample_track()
            if stop:
                track.flags[7] |= STOP
            else:
                track.source[7:9,0] = ESTIMATE
            identity = Attribution(track,self.roster,readings,allow_keeper=False)
            self.assertTrue(identity.follows(2,12,0))
            self.assertEqual(identity.at(6,0).identity_end,7)
            self.assertEqual(identity.at(6,0).last,24)
            self.assertIsNone(identity.at(7,0,measured=False))
            self.assertIsNone(identity.at(10,0))
            newly_seen = [Cue(0,2,t,"handle") for t in (10,12)]
            after = Attribution(track,self.roster,readings+newly_seen,allow_keeper=False)
            self.assertEqual(after.at(4,0).uid,1)
            self.assertIsNone(after.at(6,0))
            self.assertEqual(after.at(10,0).uid,2)
        track, _ = sample_track()
        track.source[7,0] = ESTIMATE
        bridged = Attribution(track,self.roster,readings,allow_keeper=False)
        self.assertIsNone(bridged.at(7,0))
        self.assertEqual(bridged.at(10,0).uid,1)

    def test_deep_defender_with_invisible_keeper_is_not_enough_for_role_assignment(self):
        track, _ = sample_track()
        roster = {uid:dict(side=0,role="GK" if uid==1 else "CB") for uid in range(1,12)}
        track.xy[:,1:11,0] += 15
        track.xy[:,0,0] = np.linspace(8.,9.,len(track.pts))
        track.source[:,10] = ESTIMATE
        def proposed():
            return list(keeper_cues(track,np.ones(len(track.pts),dtype=int),roster))
        self.assertFalse(proposed())
        track.source[7,10] = CAMERA
        self.assertTrue(proposed())
        track.disputes[7] = 1<<10
        self.assertFalse(proposed())
        track.xy[7,0] = (5.,34.)
        self.assertTrue(proposed())
        track.xy[7,0] = (5.,45.)
        self.assertFalse(proposed())
        track.xy[7,0] = (5.,34.)
        track.disputes[7] |= 1
        self.assertFalse(proposed())

    def test_a_foot_gap_does_not_transfer_an_action_to_an_older_mixed_label(self):
        track, _ = sample_track(56)
        track.source[28:30,0] = ESTIMATE
        # A previous display name and a newly visible handle on the same
        # anonymous path. Neither identifies the player approaching the gap.
        cues = [Cue(0,1,t,"mixed",.95,False) for t in range(1,7)]
        cues.extend(Cue(0,2,t,"handle") for t in range(30,34))
        identity = Attribution(track,self.roster,cues,allow_keeper=False)
        self.assertIsNone(identity.at(25,0))
        self.assertEqual(identity.at(30,0).uid,2)
