"""Regression cases for season statistics and safe small-sample recovery."""
import json
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from contextlib import closing
from . import fixtures, scouting_boards as board, scouting_standings as tables, lineups

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


def player(i, **values):
    return dict(dict(username=f"U{i}", team_slug="X", team_name="X", matches_played=20,
                     points=200-i, match_rating=145), **values)


def fetcher(items, hook=None):
    def get(path):
        start = int(parse_qs(urlsplit(path).query)["offset"][0])
        page = dict(count=len(items), data=items[start:start+30])
        return hook(start, page) if hook else page
    return get


class Pagination(unittest.TestCase):
    @staticmethod
    def matches():
        return [dict(id=i,datetime=f"2026-12-{26-i//13:02d}",home_score=1,away_score=1,
                     home_name=f"A{i}",away_name=f"B{i}") for i in range(1,84)]

    def test_equal_kickoffs_can_move_across_vpg_pages(self):
        items = self.matches()
        requests = []
        def get(url):
            start = int(url.split("=")[-1])
            requests.append(start)
            ordered = sorted(items,key=lambda q:(-(q["id"]//13), q["id"] if not start else -q["id"]))
            return {"count":len(items),"data":ordered[start:start+30]}
        rows = [r for page in fixtures.pages(get,"L","complete",30) for r in page]
        self.assertEqual(len(rows),len(items))
        self.assertEqual({q["id"] for q in rows},{q["id"] for q in items})
        self.assertNotEqual(requests[1],30)

    def test_incremental_marker_is_full_only_not_sliding(self):
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        items = self.matches()
        calls = []
        def scan(hour=0, force=False):
            calls.clear()
            batches = list(fixtures.inventory(c,fetcher(items,lambda start,page:calls.append(start) or page),
                                               "L","S21","complete",30,NOW+timedelta(hours=hour),force=force))
            return sum(map(len,batches))
        self.assertEqual(scan(),83)
        self.assertGreater(len(calls),1)
        self.assertLess(scan(1),83)
        self.assertEqual(calls,[0])
        self.assertLess(scan(5),83)
        self.assertEqual(scan(7),83)
        items[2]["home_score"] = 4
        self.assertEqual(scan(8),83)
        self.assertEqual(scan(9,True),83)

    def test_no_checkpoint_for_failed_or_abandoned_pass(self):
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        items = self.matches()
        g = fixtures.inventory(c,fetcher(items),"L","S21","complete",30,NOW)
        next(g)
        g.close()
        bad = fetcher(items,lambda i,b: b if not i else dict(count=84,data=b["data"]))
        with self.assertRaises(ConnectionError):
            list(fixtures.inventory(c,bad,"L","S21","complete",30,NOW))
        self.assertFalse(c.execute("SELECT 1 FROM studio_fixture_sync").fetchone())

    def test_one_season_and_same_rules_in_both_apps(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from fc27_cv_analytics.warehouse import VPGWarehouse
        from fc27_cv_analytics import vpg_sync
        from unittest.mock import patch
        with TemporaryDirectory() as d:
            wh = VPGWarehouse(Path(d)/"test.sqlite")
            with closing(wh.connect()) as c, c:
                c.execute("INSERT INTO leagues(league_slug,name,season,sync_mode) VALUES('L','Test','S21','stats_only')")
                c.execute("INSERT INTO fixtures(match_id,league_slug,season,status,home_team,away_team,kickoff_utc) VALUES(88,'L','S21','scheduled','A','B','2026-10-12')")
            def get(path):
                if path.endswith("/table/"):
                    return [dict(team_name=k,team_slug=k,played=0,wins=0,draws=0,losses=0,
                                 score_for=0,score_against=0,points=0) for k in ("A","B")]
                return dict(count=1,data=[self.matches()[0]]) if "complete" in path else dict(count=0,data=[])
            with patch.object(vpg_sync,"vpg_get",get),patch.object(board,"sync_one",return_value=0):
                result=vpg_sync.VPGSyncManager(wh).sync_league("L",0)
            self.assertEqual((result["teams"],result["fixtures"]),(2,1))
            with closing(wh.connect()) as c:
                self.assertEqual([tuple(r)for r in c.execute("SELECT match_id,status,season FROM fixtures ORDER BY 1")],
                                 [(1,"complete","S21"),(88,"unlisted","S21")])


class PublicLeague(unittest.TestCase):
    def setUp(self):
        c = self.c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.executescript("""
        CREATE TABLE leagues(league_slug PRIMARY KEY,season,sync_mode,tier_weight);
        INSERT INTO leagues VALUES ('L','S20','full_vod',1),('Other','S20','disabled',1);
        CREATE TABLE league_tables(league_slug,season,position,team_name,team_slug,
            team_abbr,played,wins,draws,losses,goals_for,goals_against,goal_diff,points,elo_rating,
            PRIMARY KEY(league_slug,season,team_slug));
        CREATE TABLE vpg_leaderboards(league_slug,season,category,rank_pos,username,nationality,
            team_name,team_slug,position_group,points,matches_played,avg_rating,goals,assists,
            tackles_made,passes_made,interceptions,saves,clean_sheet,red_card,updated_utc,
            PRIMARY KEY(league_slug,season,category,username));
        """)
        self.table = [
            dict(team_name="A", team_slug="a", played=2, wins=1, draws=1, losses=0,
                 score_for=3, score_against=1, points=4),
            dict(team_name="B", team_slug="b", played=2, wins=0, draws=1, losses=1,
                 score_for=1, score_against=3, points=1),
        ]

    def test_tables_sync_is_atomic_and_respects_cooldown(self):
        c = self.c
        result = tables.sync_due(c, lambda _: self.table, now=NOW, delay=0)
        self.assertEqual(result["tables"], 1)
        self.assertEqual(c.execute("SELECT goal_diff FROM league_tables ORDER BY position").fetchall(),
                         [(2,), (-2,)])
        c.execute("UPDATE league_tables SET elo_rating=1666")
        c.commit()
        self.assertEqual(tables.sync_due(c, self.fail, now=NOW)["tables"], 0)
        self.assertEqual(tables.sync_due(c, self.fail, now=NOW, force=True, paused=lambda: True)["deferred"], 1)
        for sample in ([self.table[0]], self.table*2,
                       [dict(self.table[0], score_for=None), self.table[1]],
                       [dict(self.table[0], score_for=9), self.table[1]],
                       [dict(self.table[0], draws=2), self.table[1]]):
            with self.assertRaises(ValueError):
                tables.publish(c, "L", "S20", sample, NOW)
        tables.publish(c, "L", "S20", {"data": self.table}, NOW)
        self.assertEqual(c.execute("SELECT min(elo_rating) FROM league_tables").fetchone()[0],1666)
        self.assertEqual(tables.publish(c, "L", "S21", self.table, NOW),0)
        self.assertEqual(tables.publish(c, "Other", "S20", self.table, NOW),0)

    def test_table_decrease_needs_independent_completed_game_count(self):
        tables.publish(self.c, "L", "S20", self.table, NOW)
        smaller = [dict(t, played=1, draws=0, score_for=t["score_for"]-1,
                        score_against=t["score_against"]-1) for t in self.table]
        for n in (None, 2):
            with self.assertRaises(ValueError):
                tables.publish(self.c, "L", "S20", smaller, NOW, completed=n)
        def get(path):
            return dict(count=1) if "matches/" in path else smaller
        self.assertEqual(tables.sync_due(self.c, get, now=NOW, force=True)["tables"], 1)
        self.assertEqual(self.c.execute("SELECT sum(played) FROM league_tables").fetchone()[0], 2)

    def test_paged_ranking_and_account_stints(self):
        rows = [player(i) for i in range(63)]
        rows[-1] = player(62, username="U0", team_name="Y", team_slug="Y")
        data = board.fetch(fetcher(rows), "L", "highest_rated")
        self.assertEqual((len(data), data.ranks[-1]), (63, 63))
        self.assertTrue(board.publish(self.c, "L", "S20", "highest_rated", data, NOW.isoformat()))
        self.assertEqual(self.c.execute("SELECT count(*) FROM studio_board_rows").fetchone()[0], 63)
        self.assertEqual(self.c.execute("SELECT count(*) FROM vpg_leaderboards").fetchone()[0], 62)
        sample = self.c.execute("SELECT metrics FROM studio_board_rows WHERE rank_pos=1").fetchone()[0]
        self.assertEqual(json.loads(sample), {"_rank": 1})
        self.assertFalse(board.publish(self.c, "L", "S20", "highest_rated", [], NOW.isoformat()))
        with self.assertRaises(ValueError):
            board.publish(self.c, "L", "S20", "highest_rated", [], (NOW+timedelta(days=1)).isoformat())
        self.assertEqual(self.c.execute("SELECT count(*) FROM studio_board_rows").fetchone()[0], 63)

    def test_tied_uneven_pages_repaired_or_kept_partial(self):
        rows = [player(i, points=10 if i in (29,30) else 39-i) for i in range(37)]
        def tie(start, page):
            if start == 30:
                page["data"][0] = rows[29]
            return page
        data = board.fetch(fetcher(rows, tie), "L", "top_assist")
        self.assertEqual(len(data), 37)
        self.assertEqual(data.ranks[29:32], [30,30,32])
        zeros = [player(i, points=0, assists=0) for i in range(130)]
        def repeat(start, page):
            if start == 30:
                page["data"] = list(zeros[:30])
            return page
        partial = board.fetch(fetcher(zeros, repeat), "L", "top_assist")
        self.assertEqual((len(partial), partial.expected), (100,130))
        self.assertTrue(board.publish(self.c, "L", "S20", "top_assist", partial, NOW.isoformat()))
        self.assertEqual(self.c.execute("SELECT expected,observed FROM studio_board_coverage").fetchone(),(130,100))
        self.assertFalse(self.c.execute("SELECT * FROM studio_board_rows WHERE username='U45'").fetchall())

    def test_malformed_and_changing_boards_preserve_previous_snapshot(self):
        rows = [player(i) for i in range(48)]
        key = ("L","S20","highest_rated")
        self.assertEqual(board.sync_one(self.c, fetcher(rows), key, NOW), 48)
        def change(start, page):
            if start:
                page["count"] += 1
            return page
        later = NOW + timedelta(hours=15)
        self.assertIsNone(board.sync_one(self.c,fetcher(rows, change), key,later))
        self.assertNotIn(key,board.due(self.c,later))
        self.assertIn(key,board.due(self.c,later+timedelta(hours=1)))
        self.assertEqual(self.c.execute("SELECT size FROM studio_board_snapshots").fetchone(), (48,))
        for update in (dict(username="  "),dict(matches_played=2.3),dict(points=True),
                       dict(match_rating=212),dict(goals=-1),dict(points=float("nan"))):
            with self.assertRaises(ValueError):
                board.parse(player(2, **update))
        self.assertEqual(board.sync_due(self.c,self.fail,paused=lambda: True)["tables"],0)

    def test_conflicting_game_totals_require_same_team_and_overall_denominator(self):
        rows = [player(i, points=2, goals=2, match_rating=None) for i in range(33)]
        def collide(start,page):
            if start==30:
                page["data"][0]=dict(rows[0],matches_played=19)
            return page
        unknown=board.fetch(fetcher(rows,collide),"L","top_scorer",matches={("u0","Y"):19})
        self.assertNotIn("U0",[r[0] for r in unknown])
        matched=board.fetch(fetcher(rows,collide),"L","top_scorer",matches={("u0","X"):19})
        self.assertEqual([r[4] for r in matched if r[0]=="U0"],[19])
        with self.assertRaises(ValueError):
            board.fetch(fetcher(rows,collide),"L","top_strikers")


class PartialLineup(unittest.TestCase):
    def setUp(self):
        self.fixture=("L","S20","2026-11-01","A","B","a","b",1,0)
        self.meta=dict(id=7,status="complete",home_score=1,away_score=0,home_id=44,away_id=55,
                       home_name="A",away_name="B",league_slug="L",season=20,home_reported=True)
        self.entries=[dict(match_id=7,user_id=i+1,username=f"u{i}",team_id=44 if i<11 else 88)
                      for i in range(22)]

    def test_single_submitted_team_survives_opponent_id_change(self):
        self.assertEqual(lineups.stage(7,self.fixture,self.meta,self.entries)[0],"club_conflict")
        side=lineups.verified_side(7,self.fixture,self.meta,self.entries[::-1])
        self.assertEqual(len(side),11)
        self.assertEqual({row[2] for row in side},set(range(1,12)))
        self.assertEqual({row[6] for row in side},{"A"})

    def test_other_team_cannot_contaminate_recovered_eleven(self):
        for edit in (dict(user_id=3),dict(username="U7"),dict(team_id=99),dict(match_id=88)):
            entries=[*self.entries[:-1],dict(self.entries[-1],**edit)]
            self.assertEqual(lineups.verified_side(7,self.fixture,self.meta,entries),[])
        for edit in (dict(home_reported=False),dict(home_score=3),dict(league_slug="Z")):
            self.assertEqual(lineups.verified_side(7,self.fixture,dict(self.meta,**edit),self.entries),[])
        self.assertEqual(lineups.verified_side(7,self.fixture,self.meta,self.entries[1:]),[])
