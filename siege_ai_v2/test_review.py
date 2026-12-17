"""Offline regression tests for the Studio worker. No network or production writes."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
from . import auto_queue as queue, fixtures, possession
from .coverage import FrameStore, assess, inspect_broadcast, score_changes
from .pipeline import _persist_vod_player_stats_sqlite
from .stage3_tracker import FusedPlayer, FusedBall, TrackedWorldFrame
from .stage4_identity import RosterIdentitySolver, RosterPlayer
from .stage6_tactics import aggregate_player_vod_telemetry


def frame(i, home=True, x=30, live=True, source="dfine"):
    f = TrackedWorldFrame(i,i/10,live,1,"camera",1.)
    f.home_players = [FusedPlayer(1,"HOME",False,x if home else x-5,34,0,0,0,"main_cam",username="One")]
    f.away_players = [FusedPlayer(2,"AWAY",False,x+5 if home else x,34,0,0,0,"main_cam",username="Two")]
    f.ball = FusedBall(x,34,0,0,0,0,None,source)
    return f


def report(frames, cuts=()):
    players = aggregate_player_vod_telemetry(frames,[],[])
    review = possession.enrich(frames,[],[],players,True,set(cuts),120)
    return players,review


class ReviewTests(unittest.TestCase):
    def test_simultaneous_coverage_ignores_fills_duplicates_and_replays(self):
        from .coverage import reconstruction_coverage
        from dataclasses import replace
        frames = [frame(i) for i in [0, 1, 10, 20, 30, 40]]
        for f in frames:
            f.home_players = [replace(f.home_players[0],track_id=i) for i in range(11)]
            f.away_players = [replace(f.away_players[0],track_id=i+11) for i in range(11)]
        frames[2].away_players[0].source = "rts_imputed"
        frames[3].ball.source = "rts_imputed"
        frames[4].away_players[0].track_id = 0
        frames[5].is_live = False
        counts = reconstruction_coverage(frames)
        self.assertEqual(counts["live_seconds_sampled"], 4)
        self.assertEqual(counts["seconds_with_all_22_and_ball"], 1)
        self.assertEqual(counts["all_22_and_ball_samples"], 2)
        self.assertEqual(counts["duplicate_track_samples"], 1)
        self.assertEqual(counts["ball_samples"], 4)
        self.assertEqual(counts["both_eight_samples"], 4)
        self.assertTrue(counts["shape_coverage_pass"])
        frames[0].home_players = frames[0].home_players[:7]
        self.assertFalse(reconstruction_coverage(frames)["shape_coverage_pass"])

    def test_control_diagnostics_account_for_every_sample(self):
        frames = [frame(i) for i in range(10)]
        frames[0].is_live = False
        frames[1].ball = None
        frames[2].away_players[0].x_m = 30
        frames[3].ball.speed_m_s = 18
        frames[4].ball.x_m = 50
        frames[5].away_players[0].source = "rts_imputed"
        frames[5].away_players[0].x_m = 30
        _, review = report(frames, cuts=[8])
        audit = review["control_diagnostics"]
        self.assertEqual(audit["samples"], dict(inactive=1, no_observed_ball=1, contested_pitch=1,
            fast_or_high_ball=1, outside_reach=1, pitch_contact=5))
        self.assertEqual(audit["contacts"], dict(sustained=3, too_short=2))
        self.assertEqual(audit["spells"], 1)
        self.assertIsNone(review["control_spells"][0]["pressure_m"])

    def test_unseen_receiver_excluded_from_accuracy(self):
        ev = SimpleNamespace(team="HOME",player_username="One",category="PASS",outcome="UNKNOWN",
            xg=0,xt_delta=0,vaep_delta=0,defenders_bypassed=0,under_pressure=True,playstyle_plus="NONE",
            precision_indicator="NONE",is_first_time=False,start_xy=(10,5),end_xy=(32,15))
        frames=[frame(i) for i in range(8)]
        players=aggregate_player_vod_telemetry(frames,[ev],[])
        review=possession.enrich(frames,[ev],[],players,True,set(),0)
        self.assertIsNone(players["One"]["pass_acc_pct"])
        self.assertIsNone(players["One"]["press_resistance_pct"])
        self.assertEqual(review["teams"]["HOME"]["unknown"],1)

    def test_control_change(self):
        p,r = report([frame(i,i<5 or i>=10) for i in range(15)])
        self.assertEqual(len(r["turnovers"]),2)
        self.assertEqual(r["turnovers"][0]["vod_s"],120.5)
        self.assertEqual(p["One"]["turnovers_own_half"],1)
        self.assertEqual(p["One"]["quick_regains"],1)
        self.assertEqual(p["Two"]["possessions_won"],1)
        self.assertEqual(p["Two"]["turnovers_own_half"],0)

    def test_no_phantom_regains(self):
        for frames, cuts in [
            ([frame(i,i!=5) for i in range(12)],[]),
            ([frame(i,i<5) for i in range(12)],[5]),
            ([frame(i,i<5,live=i!=5) for i in range(12)],[]),
            ([frame(i,i<5,source="rts_imputed" if i>=5 else "dfine") for i in range(12)],[]),
            ([frame(i,i<5,x=30 if i<5 else 80) for i in range(12)],[]),
        ]:
            self.assertFalse(report(frames,cuts)[1]["turnovers"])

    def test_board_dimensions_and_cache(self):
        store = FrameStore()
        try:
            for i in range(14):
                store.append(np.full((360,640,3),i,np.uint8))
            result,cov = inspect_broadcast(store,6,"fixture","Home","Away")
            self.assertEqual((result.width,result.height,result.total_frames,result.src_fps),(640,360,14,6))
            self.assertFalse(cov["clock_complete"])
            self.assertLessEqual(len(store.cache),8)
            self.assertEqual(len(store[1:4]),3)
        finally:
            store.close()

    def test_clock_and_fixture(self):
        samples = [(i,i*6,"ACG","DP") for i in range(0,900,10)]
        self.assertTrue(assess(samples,"ACG PCS","DP ESPORT",800)["verified"])
        self.assertFalse(assess(samples,"ACG PCS","Different",800)["verified"])
        self.assertFalse(assess(samples[:10],"ACG PCS","DP ESPORT",45)["verified"])
        more = [(t+900,clock,h,a) for t,clock,h,a in samples]
        self.assertTrue(assess(samples+more,"ACG PCS","DP ESPORT",1500)["clock_reset"])
        self.assertEqual(score_changes([(i,s) for i,s in enumerate([(0,0)]*4+[(3,0)]+[(1,0)]*4)])[1],"1-0")

    def test_position_alone_never_names_a_player(self):
        solver = RosterIdentitySolver("H","A",Path("no-such-db"),match_id=99)
        solver.home_roster=[RosterPlayer("Candidate","CM","CM","ANY",65)]
        frames = [frame(i) for i in range(5)]
        for f in frames:
            f.home_players[0].username = f.away_players[0].username = ""
        self.assertFalse(solver.solve_global_identities(frames))
        solver.direct[1]["Candidate"]=2
        solver.evidence[1,"Candidate"].update([0,1])
        solver.votes[1]["Candidate"]=7.
        self.assertEqual(solver.solve_global_identities(frames,cuts={3})[1][0],"Candidate")
        self.assertFalse(frames[3].home_players[0].username)

    def test_fixed_hud_and_conflicting_tracks(self):
        solver = RosterIdentitySolver("H","A",Path("no-such-db"),match_id=99)
        solver.home_roster=[RosterPlayer("Candidate","CM","CM","ANY",65)]
        frames = [frame(i) for i in range(6)]
        for f in frames:
            f.home_players[0].username = f.away_players[0].username = ""
        solver.hud_votes=[(0,i,1,"Candidate",1.) for i in range(6)]
        self.assertFalse(solver.solve_global_identities(frames))
        solver.overhead[1]["Candidate"]=2
        solver.overhead[3]["Candidate"]=2
        self.assertFalse(solver.solve_global_identities(frames))

    def test_overhead_repeat(self):
        from unittest.mock import Mock
        solver = RosterIdentitySolver("H","A",Path("no-such-db"),match_id=99)
        solver.home_roster=[RosterPlayer("Candidate","CM","CM","ANY",65)]
        solver.home_names=["Candidate"]
        solver.ocr=Mock()
        solver.ocr.text_recognizer.return_value=([("Candidate",.99)],None)
        frames = [frame(i) for i in range(2)]
        for f in frames:
            f.home_players[0].username = f.away_players[0].username = ""
            f.home_players[0].cam_box=(90,100,110,150)
            img=np.zeros((720,1280,3),np.uint8)
            img[71:77,76:125:2,:]=220
            solver._read_overhead(img,f)
        self.assertEqual(solver.solve_global_identities(frames)[1][0],"Candidate")

    def test_idempotent_storage(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d)/"db.sqlite"
            db.touch()
            players,_ = report([frame(i,i<5) for i in range(15)])
            for p in players.values():
                p.update(observed_s=1.5)
            for _ in range(2):
                _persist_vod_player_stats_sqlite(db,"r",players,{"verified":True,"away_vaep":2},[],"H","A")
            conn = sqlite3.connect(db)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*),SUM(possessions_won),SUM(possessions_lost) FROM vod_player_stats").fetchone(),(2,1,1))
                self.assertEqual(conn.execute("SELECT away_vaep FROM vod_runs_meta").fetchone()[0],2)
            finally:
                conn.close()

    def test_no_pagination_cap_or_infinite_loop(self):
        def get(url):
            start = int(url.split("=")[-1])
            return dict(count=81,data=[dict(id=i) for i in range(start+1,min(start+31,82))])
        self.assertEqual(sum(map(len,fixtures.pages(get,"test","complete",30))),81)
        with self.assertRaises(ConnectionError):
            list(fixtures.pages(lambda _:get("offset=0"),"test","complete",30))


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name)/"db.sqlite"
        self.conn = sqlite3.connect(self.db)
        self.conn.executescript("""
            CREATE TABLE leagues(league_slug TEXT PRIMARY KEY,season TEXT,sync_mode TEXT);
            INSERT INTO leagues VALUES ('tracked','S20','full_vod'),('stats','S20','stats_only'),('off','S20','disabled');
            CREATE TABLE clubs(team_name TEXT,team_slug TEXT);
            CREATE TABLE fixtures(match_id INTEGER PRIMARY KEY, league_slug TEXT,season TEXT,matchday INTEGER,
                kickoff_utc TEXT,status TEXT,home_team TEXT,home_slug TEXT,away_team TEXT,away_slug TEXT,
                home_score INTEGER,away_score INTEGER,is_forfeit INTEGER,data_synced INTEGER DEFAULT 0);
            CREATE TABLE player_matches(match_id INTEGER,vpg_user_id INTEGER,team_name TEXT);
        """)
        queue.ensure_auto_queue_schema(self.conn)

    def tearDown(self):
        self.conn.close()
        self.temp.cleanup()

    def test_inventory(self):
        def get(path):
            self.assertNotIn("/off/",path)
            if path.startswith("matches/"):
                return [] if path.endswith("data/") else {}
            if "scheduled" in path:
                return []
            start = 1 if "/tracked/" in path else 2
            return [dict(id=start,datetime="2026-10-28T20:00:00Z",home_name="A",away_name="B",home_score=0,away_score=1)]
        for expected in [1,0]:
            data = fixtures.scan(self.conn,get,queue._extract_club_name_slug,datetime(2026,12,11,tzinfo=timezone.utc),30)
            self.assertEqual(data["enqueued"],expected)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM fixtures").fetchone()[0],2)
        self.assertEqual(self.conn.execute("SELECT match_id,status FROM vod_processing_queue").fetchall(),[(1,"QUEUED")])
        self.conn.execute("UPDATE vod_processing_queue SET score_str='1-1',priority=200")
        fixtures.scan(self.conn,get,queue._extract_club_name_slug,datetime(2026,12,11,tzinfo=timezone.utc),30)
        self.assertEqual(self.conn.execute("SELECT score_str,priority FROM vod_processing_queue").fetchone(),("0-1",200))
        self.conn.execute("UPDATE vod_processing_queue SET status='ARCHIVED'")
        fixtures.scan(self.conn,get,queue._extract_club_name_slug,datetime(2026,12,11,tzinfo=timezone.utc),30)
        self.assertEqual(self.conn.execute("SELECT status FROM vod_processing_queue").fetchone()[0],"ARCHIVED")

    def test_expired_vod(self):
        self.conn.execute("INSERT INTO vod_processing_queue(match_id) VALUES(7)")
        self.assertEqual(queue._schedule_backoff_or_stop(self.conn,7,1,"2022-01-01","expired"),"NO_VOD")
        self.assertEqual(self.conn.execute("SELECT status FROM vod_processing_queue").fetchone()[0],"NO_VOD")

    @patch.object(queue,"is_fc27_running",return_value=True)
    def test_gaming_guard(self,_):
        self.assertEqual(queue.process_next_queued_match(self.db)["status"],"PAUSED_GAMING")

    @patch.object(queue,"is_fc27_running",return_value=False)
    @patch.object(queue,"gather_linked_twitch_channels",return_value=[])
    @patch.object(fixtures,"hydrate",return_value=False)
    def test_recent_before_backfill(self,*mocks):
        self.conn.execute("""INSERT INTO fixtures(match_id,status,is_forfeit)
                             VALUES(1,'complete',0),(2,'complete',0)""")
        self.conn.execute("""INSERT INTO vod_processing_queue(match_id,league_slug,priority,kickoff_utc)
                             VALUES(1,'tracked',100,'2022-01-01'),(2,'tracked',55,datetime('now','-1 hour'))""")
        self.conn.commit()
        self.assertEqual(queue.process_next_queued_match(self.db)["match_id"],2)

    @patch.object(queue,"is_fc27_running",return_value=False)
    @patch.object(queue,"gather_linked_twitch_channels",return_value=[])
    @patch.object(fixtures,"hydrate",return_value=False)
    def test_retry_and_exclusion(self,*mocks):
        self.conn.execute("INSERT INTO vod_processing_queue(match_id,priority,status,next_retry_utc) VALUES (10,190,'WAITING_VOD','2999-01-01')")
        self.conn.commit()
        self.assertEqual(queue.process_next_queued_match(self.db)["status"],"IDLE")
        self.conn.execute("UPDATE vod_processing_queue SET next_retry_utc=''")
        self.conn.commit()
        self.assertEqual(queue.process_next_queued_match(self.db)["status"],"WAITING_VOD")
        self.assertEqual(self.conn.execute("SELECT attempts FROM vod_processing_queue").fetchone()[0],1)
        self.conn.execute("UPDATE vod_processing_queue SET next_retry_utc=''")
        self.conn.execute("INSERT INTO vod_processing_queue(match_id,status,updated_utc) VALUES(20,'PROCESSING','2999-01-01')")
        self.conn.commit()
        self.assertEqual(queue.process_next_queued_match(self.db)["status"],"IDLE")


if __name__ == "__main__":
    unittest.main()
