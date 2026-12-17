"""Replay complete, missing, ambiguous and corrected public VPG profiles offline."""
import json
import os
from pathlib import Path
import sqlite3
import threading
import unittest

from siege_engine.store import connect
from siege_engine.vpg.importer import Provider, count, dispatch, store_contracts


class PublicFields(unittest.TestCase):
    def test_partial_report(self):
        for x in (None, -1, "1.5", 1.5, 2**31, "?", True, float("inf")):
            self.assertIsNone(count(x))
        self.assertEqual((count("0"), count(2.), count(True, "clean_sheet")), (0, 2, 1))

    def test_paused_provider_cannot_contact_vpg(self):
        paused = threading.Event()
        paused.set()
        provider = Provider()
        self.addCleanup(provider.close)
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        with self.assertRaisesRegex(RuntimeError, "paused"):
            provider.request(c, dict(action="profile", username="Demo"), paused)


@unittest.skipUnless(os.environ.get("SIEGE_TEST_LIBRARY"), "requires a migrated fixture library")
class ProfileImport(unittest.TestCase):
    def setUp(self):
        # Exercise the actual schema without copying any private rows into the tests.
        src = connect(Path(os.environ["SIEGE_TEST_LIBRARY"]), read_only=True)
        self.addCleanup(src.close)
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        for t in ("player_meta", "clubs", "club_contracts", "fixtures", "player_matches",
                  "studio_aliases", "studio_references", "studio_club_ids", "player_ratings"):
            self.c.execute(src.execute("SELECT sql FROM sqlite_master WHERE name=?", (t,)).fetchone()[0])
        self.person = dict(id=14, username="Demo", nationality="be", position="LCB",
                           email="private", given_name="private", image_id="art")
        self.feed = {
            "users/demo/": self.person, "users/Demo/": self.person,
            "users/Demo/contracts/": [dict(team_name="Club", team_slug="club-fc", status="active")],
            "users/Demo/seasons/": [18, "19", 19],
            "users/Demo/match_data/?season=19": [
                dict(user_id=14, match_id=n, team_name="Club", position="RCB", goals=0, shots=None,
                     tackles_made=2, passes_made=2.5, match_rating="7.5") for n in (15, 16, 17, 18)],
            "users/Demo/match_data/?season=18": [dict(teams="?", match_id=19)],
        }
        with self.c:
            self.c.execute("""INSERT INTO fixtures(match_id,season,league_slug,home_team,away_team,
                    home_slug,away_slug,home_score,away_score,kickoff_utc)
                VALUES (15,'S19','prem','Other','Club','ot','club-fc',3,2,'2026-03-08T19:00:00')""")
            self.c.execute("""INSERT INTO fixtures(match_id,season,league_slug,home_team,away_team,
                    data_synced) VALUES(16,'S19','cup','Club','Other',1)""")
            self.c.execute("""INSERT INTO player_matches(match_id,username,vpg_user_id,goals)
                            VALUES(17,'Previous',14,7)""")
            self.c.execute("INSERT INTO clubs(team_slug,team_name) VALUES('club-fc','Club')")

    def get(self, path):
        self.assertFalse(self.c.in_transaction)
        return self.feed.get(path)

    def request(self, action="profile", **kw):
        return dispatch(self.c, dict(action=action, username="demo", **kw), self.get)

    def test_report_and_archive(self):
        self.assertEqual(self.request(), ("Demo", 3))
        self.assertEqual(self.request(), ("Demo", 0))
        self.assertEqual(self.c.execute("""SELECT match_id,league_slug,team_slug,team_gf,team_ga,
            team_result,match_date FROM player_matches WHERE username='Demo' ORDER BY match_id""").fetchall(),
            [(15, "prem", "club-fc", 2, 3, "L", "2026-03-08"),
             (18, "", "", None, None, "", ""), (19, "", "", None, None, "", "")])
        self.assertEqual(self.c.execute("""SELECT shots,goals,tackles_made,passes_made,position_group,
            match_rating FROM player_matches WHERE match_id=15""").fetchone(), (None, 0, 2, None, "CB", 7.5))
        self.assertEqual(self.c.execute("SELECT goals FROM player_matches WHERE match_id=17").fetchone(), (7,))
        self.assertNotIn("private", " ".join(self.c.iterdump()))
        self.assertEqual(self.c.execute("SELECT count(*) FROM studio_aliases").fetchone(), (1,))

    def test_changed_handle_and_unavailable_pages(self):
        self.request()
        self.person.update(id=15)
        with self.assertRaises(ValueError):
            self.request()
        self.person.update(id=14)
        self.feed["users/Demo/contracts/"] = None
        self.feed["users/Demo/seasons/"] = None
        self.request()
        self.assertEqual(self.c.execute("""SELECT active_club_slug,seasons_json,vpg_user_id
            FROM player_meta""").fetchone(), ("club-fc", "[19, 18]", 14))

    def test_ambiguous_evidence_is_atomic(self):
        games = self.feed["users/Demo/match_data/?season=19"]
        games.append({**games[0], "goals": 99})
        with self.assertRaises(ValueError):
            self.request()
        games[-1]["user_id"] = 99
        with self.assertRaises(ValueError):
            self.request()
        self.assertEqual(self.c.execute("SELECT count(*) FROM player_meta").fetchone(), (0,))
        self.assertEqual(self.c.execute("SELECT count(*) FROM player_matches").fetchone(), (1,))

    def test_club_contracts_scope_and_rename(self):
        row = dict(status="active", username="Demo", user_id=14, team_id=51)
        url = "teams/club-fc/contracts/"
        self.feed[url] = [row]
        self.assertEqual(self.request("contracts", slug="club-fc"), ["Demo"])
        self.assertEqual(self.request("roster", slug="club-fc"), 1)
        for bad in ([], [row, row], [dict(row, team_id=41)], dict(results=[row], count=2),
                    dict(results=[row], next="..."), [dict(row, status="")]):
            with self.assertRaises(ValueError):
                store_contracts(self.c, "club-fc", "Club", bad)
            self.assertEqual(self.c.execute("SELECT vpg_user_id FROM studio_references").fetchall(), [(14,)])
        self.feed[url] = [dict(row, user_id=51)]
        self.assertEqual(self.request("roster", slug="club-fc"), 0)
        self.assertEqual(self.c.execute("SELECT vpg_user_id FROM studio_references").fetchall(), [(51,)])
        self.assertEqual(self.c.execute("SELECT vpg_user_id FROM player_meta").fetchall(), [(14,)])

    def test_public_art_and_awards(self):
        self.feed["users/Demo/medals/"] = [dict(name="Winner", id=i, email="private") for i in range(1, 15)]
        self.feed["teams/club-fc/"] = dict(logo_id="logo")
        self.assertEqual(len(self.request("medals")), 12)
        saved = self.c.execute("SELECT medals_json FROM player_meta").fetchone()[0]
        self.assertEqual(len(json.loads(saved)), 14)
        self.assertNotIn("private", saved)
        self.assertEqual(self.request("avatar"), "art")
        self.assertEqual(self.request("logo", slug="club-fc"), "logo")
        self.assertEqual(self.request("enrich", players=["demo", "demo", "missing"]), ["BE"])
