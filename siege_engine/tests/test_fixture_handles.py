"""Fixture-scoped gaming handles must never outlive their account binding."""
import sqlite3
import unittest

from siege_engine.store import context, table
from siege_engine.vpg.importer import current_handles, dispatch


class FixtureHandles(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.executescript("""
            CREATE TABLE fixtures(match_id,season,league_slug,kickoff_utc,
                home_team,away_team,home_slug,away_slug,home_score,away_score,status,is_forfeit);
            CREATE TABLE player_matches(match_id,username,vpg_user_id,team_name,team_slug,
                position,position_idx,team_formation,goals,assists,shots,tackles_made,saves,
                match_rating,is_forfeit);
            CREATE TABLE player_meta(username,vpg_user_id);
            CREATE TABLE studio_aliases(handle,vpg_user_id);
            INSERT INTO fixtures VALUES(1,'S19','test','2025-01-02','A','B','a','b',3,2,'complete',0);
        """)
        with self.c:
            for uid in range(1,23):
                team="A" if uid<=11 else "B"
                self.c.execute("""INSERT INTO player_matches(match_id,username,vpg_user_id,
                    team_name,team_slug,is_forfeit) VALUES(1,?,?,?,?,0)""",
                    (f"Demo{uid}",uid,team,team.lower()))
        self.ctx=context(self.c,1)
        self.requests=[]

    def get(self,path):
        self.assertFalse(self.c.in_transaction)
        self.requests.append(path)
        uid=int(path.split("/")[1][4:])
        return dict(id=uid,username=f"demo{uid}",xbox=f"Game_{uid}",psn=None,origin="",
                    email="private")

    def warm(self,get=None):
        return dispatch(self.c,dict(action="fixture_handles",mid=1,roster_sha=self.ctx["sha"]),
                        get or self.get)

    def test_cache_is_fresh_per_account_and_explicit_unlink_is_respected(self):
        self.assertEqual(self.warm(),22)
        self.assertEqual(self.warm(),0)
        self.assertEqual(len(self.requests),22)
        self.assertNotIn("private","\n".join(self.c.iterdump()))
        with self.c:
            self.c.execute("""UPDATE vod_gaming_handles SET checked_utc=datetime('now','-8 days')
                              WHERE vpg_user_id=1""")
        self.assertNotIn(1,current_handles(self.c,self.ctx["roster"]))
        self.assertEqual(self.warm(lambda path:dict(self.get(path),xbox=None)),1)
        self.assertEqual(current_handles(self.c,self.ctx["roster"])[1],[None,None,None])
        self.assertEqual(len(self.requests),23)

    def test_expiry_during_capture_cancels_publication_even_for_unchanged_lineup(self):
        from siege_engine import jobs, pipeline
        from siege_engine.vision.name_reader import aliases,vocabulary_sha
        self.assertEqual(self.warm(),22)
        table,verified=aliases(self.c,self.ctx)
        expected=vocabulary_sha(table,verified)
        self.assertEqual(expected,vocabulary_sha(dict(reversed(list(table.items()))),verified))
        self.assertNotEqual(expected,vocabulary_sha(table,set()))
        pipeline.check_vocabulary(self.c,1,expected)
        with self.c:
            self.c.execute("""UPDATE vod_gaming_handles SET checked_utc=datetime('now','-8 days')
                              WHERE vpg_user_id=1""")
        self.assertEqual(context(self.c,1)["sha"],self.ctx["sha"])
        with self.assertRaises(jobs.Cancelled):
            pipeline.check_vocabulary(self.c,1,expected)

    def test_wrong_profiles_and_reused_login_are_not_cached(self):
        with self.c:
            self.c.execute("INSERT INTO studio_aliases VALUES ('DEMO3',400)")
        def incorrect(path):
            user=self.get(path)
            if user["id"]==1:
                user["id"]=999
            elif user["id"]==2:
                user["username"]="A different user"
            return user
        self.assertEqual(self.warm(incorrect),19)
        self.assertNotIn("users/Demo3/",self.requests)
        cached=current_handles(self.c,self.ctx["roster"])
        self.assertEqual(set(cached),set(range(4,23)))

    def test_conflict_after_cache_removes_both_registered_and_display_aliases(self):
        from siege_engine.vision.name_reader import aliases
        self.assertEqual(self.warm(),22)
        with self.c:
            self.c.execute("INSERT INTO studio_aliases VALUES ('DEMO3',400)")
        self.assertNotIn(3,current_handles(self.c,self.ctx["roster"]))
        roster,verified=aliases(self.c,self.ctx)
        self.assertNotIn(3,roster.values())
        self.assertNotIn("GAME_3",verified)
        self.assertEqual(self.warm(),0)

    def test_unreadable_long_alias_can_still_block_compact_collision(self):
        from siege_engine.vision.ocr_gpu import roster
        self.assertEqual(roster({1:["TheVeryLongName"],2:["The_Very_Long_Name"]}),{})

    def test_only_unique_prior_appearances_are_weak_aliases(self):
        from siege_engine.vision.name_reader import aliases
        self.warm()
        with self.c:
            self.c.execute("ALTER TABLE player_matches ADD COLUMN match_date")
            self.c.executemany("""INSERT INTO player_matches(match_id,username,vpg_user_id,
                match_date,is_forfeit) VALUES(2,?,?,?,?)""",[
                ("PriorName",1,"2024-12-01",0),("FutureName",2,"2025-01-03",0),
                ("AncientName",3,"2020-01-01",0),("NoShow",4,"2024-12-01",1),
                ("OtherName",5,"2024-12-01",0),("OtherName",400,"2024-11-01",0)])
        roster,verified=aliases(self.c,self.ctx)
        self.assertEqual(roster["PRIORNAME"],1)
        self.assertNotIn("PRIORNAME",verified)
        self.assertFalse({"FUTURENAME","ANCIENTNAME","NOSHOW","OTHERNAME"}&roster.keys())

    def test_unavailable_or_malformed_cannot_destroy_previous_cache(self):
        self.warm()
        with self.c:
            self.c.execute("UPDATE vod_gaming_handles SET checked_utc=datetime('now','-10 days')")
        old=self.c.execute("SELECT * FROM vod_gaming_handles ORDER BY 1").fetchall()
        for unavailable in (None,{"id":1},dict(self.get("users/Demo1/"),psn=[]),
                            dict(self.get("users/Demo1/"),psn="bad\nname")):
            self.assertEqual(self.warm(lambda path:unavailable),0)
        calls=[]
        def outage(path):
            calls.append(path)
            raise TimeoutError("offline")
        self.assertEqual(self.warm(outage),0)
        self.assertEqual(len(calls),2)
        self.assertEqual(old,self.c.execute("SELECT * FROM vod_gaming_handles ORDER BY 1").fetchall())
        self.assertEqual(current_handles(self.c,self.ctx["roster"]),{})

    def test_roster_change_during_refresh_aborts_every_pending_update(self):
        def changed(path):
            user=self.get(path)
            if user["id"]==22:
                with self.c:
                    self.c.execute("UPDATE player_matches SET username='Renamed' WHERE vpg_user_id=9")
            return user
        with self.assertRaisesRegex(ValueError,"roster changed"):
            self.warm(changed)
        self.assertFalse(table(self.c,"vod_gaming_handles"))
        with self.assertRaisesRegex(ValueError,"Stale"):
            self.warm()
        self.assertEqual(len(self.requests),22)

    def test_pause_or_writer_exclusion(self):
        def interrupted(path):
            raise InterruptedError("game paused")
        with self.assertRaises(InterruptedError):
            self.warm(interrupted)
        with self.c:
            self.c.execute("INSERT INTO player_meta VALUES('Demo3',3)")
            with self.assertRaisesRegex(RuntimeError,"transaction"):
                self.warm()
        self.assertEqual(self.requests,[])

    def test_aliases_ignore_wrong_account_cache_and_ambiguous_compact_spelling(self):
        from siege_engine.vision.name_reader import aliases
        self.warm()
        with self.c:
            self.c.execute("UPDATE vod_gaming_handles SET username='OldName' WHERE vpg_user_id=1")
            self.c.execute("UPDATE vod_gaming_handles SET psn='Game2' WHERE vpg_user_id=3")
        roster,verified=aliases(self.c,self.ctx)
        self.assertNotIn("GAME_1",roster)
        self.assertNotIn("GAME_2",roster)
        self.assertNotIn("GAME2",roster)
        self.assertEqual(roster["GAME4"],4)
        self.assertNotIn("GAME4",verified)
        self.assertIn("GAME_4",verified)
        self.assertNotIn("DEMO4",verified)
        self.assertEqual(self.warm(),1)
