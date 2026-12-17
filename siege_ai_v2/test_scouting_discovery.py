from datetime import timedelta
from pathlib import Path
import sqlite3
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch

from . import scouting_discovery as sources, auto_queue as q
from .scouting_gate import full_clock, supported, Withheld
from . import scouting_dispatch as dispatch, scouting_sources, queue_lease


class Library(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name)/"test.sqlite"
        c = self.c = sqlite3.connect(self.db)
        self.addCleanup(c.close)
        q.ensure_auto_queue_schema(c)
        c.executescript("""
        CREATE TABLE leagues(league_slug TEXT PRIMARY KEY, sync_mode TEXT);
        INSERT INTO leagues VALUES('test','full_vod');
        CREATE TABLE fixtures(match_id INTEGER PRIMARY KEY, home_team, away_team, home_slug, away_slug,
            kickoff_utc, home_score, away_score, is_forfeit, status, season, league_slug);
        CREATE TABLE player_matches(match_id INTEGER, vpg_user_id INTEGER, username TEXT, team_name TEXT,
            position, is_forfeit, position_idx, team_formation);
        CREATE TABLE clubs(team_slug,team_name,team_abbr);
        CREATE TABLE player_meta(username,vpg_user_id,twitch_login,hydrated_utc);
        INSERT INTO fixtures VALUES(23,'ACG Prolific','BTD eSports','ACG','btd',
            datetime('now','-2 days'),2,1,0,'complete','S20','test');
        INSERT INTO vod_processing_queue(match_id,home_team,away_team,home_slug,away_slug,league_slug,
            score_str,kickoff_utc)
          SELECT match_id,home_team,away_team,home_slug,away_slug,league_slug,'2-1',kickoff_utc FROM fixtures;
        """)
        c.executemany("INSERT INTO player_matches VALUES(23,?,?,?,?,0,?,'442')",
                      [(i, f"Scout {i}", "ACG Prolific" if i <= 11 else "BTD eSports",
                       ("GK", "CDM", "ST")[min(2, (i-1)%11)], i) for i in range(1, 23)])
        c.commit()
        self.now = q._iso(q._now_utc())
        self.actor = (1, "Scout 1", "ACG Prolific")
        self.profile = dict(id=1, username="Scout 1", twitch="https://twitch.tv/GoalViewer", xbox="xPlayer")
        self.video = dict(id="1234", game=dict(name="EA Sports FC 27"),
                          createdAt=q._iso(q._now_utc()-timedelta(days=2, minutes=2)), lengthSeconds=1200)

    def bind(self):
        self.assertEqual(sources.remember(self.c, self.actor, self.profile, self.now), "linked")
        return sources.refresh_catalogue(self.c, ["goalviewer"], 1, lambda: None,
            fetch=lambda *a, **k: [self.video], wait=lambda n: None)


class Discovery(Library):
    def test_require_exact_roster(self):
        self.assertEqual(sources.eligible(self.c), [23])
        self.c.execute("UPDATE player_matches SET vpg_user_id=1 WHERE vpg_user_id=22")
        self.assertEqual(sources.eligible(self.c), [])
        self.c.execute("UPDATE player_matches SET vpg_user_id=22 WHERE position_idx=22")
        self.c.execute("UPDATE fixtures SET is_forfeit=1")
        self.assertEqual(sources.eligible(self.c), [])

    def test_prioritize_remaining_keepers_and_pivots(self):
        rows = sources.lookups(self.c, [23])
        self.assertEqual({r[0] for r in rows[:4]}, {1, 2, 12, 13})
        self.assertEqual(len(rows), 22)
        self.bind()
        self.assertEqual(len(sources.lookups(self.c, [23])), 21)
        self.assertNotIn(self.actor, sources.lookups(self.c, [23]))

    def test_strict_ids_even_when_channel_is_valid(self):
        for bad in (dict(id=2), dict(username="Scout 2"), dict(id=True), dict(twitch="https://example.net/fake")):
            self.assertIn(sources.remember(self.c, self.actor, dict(self.profile, **bad), self.now),
                          ("unmatched", "invalid"))
        self.assertEqual(sources.channels(self.c, [23]), [])
        self.assertEqual(self.c.execute("SELECT count(*) FROM vod_gaming_handles").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT count(*) FROM player_stream_checks").fetchone()[0], 0)

    def test_changed_lineup_cannot_receive_another_account(self):
        self.c.execute("UPDATE player_matches SET username='New handle' WHERE vpg_user_id=1")
        self.c.commit()
        self.assertEqual(sources.remember(self.c, self.actor, self.profile, self.now), "unmatched")

    def test_reuses_public_archive_and_rejects_stale_links(self):
        self.assertEqual(self.bind(), {"refreshed": 1})
        r, = sources.ranked_views(self.db, 23)
        self.assertEqual((r["owner"], r["role"], r["vod"]), (1, "GK", "1234"))
        self.assertEqual(sources.refresh_catalogue(self.c, ["goalviewer"], 1, self.fail), {})
        self.assertEqual(sources.remember(self.c, self.actor, dict(self.profile, twitch="other"), "2001-01-01"), "newer")
        self.assertEqual(sources.channels(self.c, [23]), ["goalviewer"])
        self.assertEqual(sources.remember(self.c, self.actor, dict(self.profile, twitch=None), self.now), "unlinked")
        self.assertEqual(sources.ranked_views(self.db, 23), [])

    def test_no_download_on_cooldown_or_failed_caches(self):
        self.bind()
        with self.c:
            self.c.execute("INSERT INTO vpg_cooldown VALUES(1,?)", (time.time()+300,))
            self.c.execute("UPDATE twitch_channels SET sub_only_until_utc=datetime('now','+1 day')")
        self.assertEqual(sources.refresh_profiles(self.c, [23], 3, lambda: None, fetch=self.fail, wait=self.fail),
                         {"cooldown": 1})
        self.assertEqual(sources.channels(self.c, [23]), [])
        self.assertEqual(sources.refresh_catalogue(self.c, ["goalviewer"], 1, lambda: None, max_age=0,
                                                  wait=self.fail, fetch=self.fail), {})

    def test_malformed_catalogue_does_not_destroy_good_data(self):
        self.bind()
        stats = sources.refresh_catalogue(self.c, ["goalviewer"], 1, lambda: None, max_age=-1,
                                         wait=lambda n: None, fetch=lambda *a, **k: [dict(id="bad")])
        self.assertEqual(stats, {"invalid": 1})
        self.assertEqual(sources.ranked_views(self.db, 23)[0]["vod"], "1234")

    def test_explicit_restriction_excludes_the_whole_vod(self):
        self.bind()
        with self.c:
            self.c.execute("INSERT INTO vod_restricted VALUES('1234',datetime('now','+1 hour'))")
        self.assertEqual(sources.ranked_views(self.db, 23), [])

    def test_partner_sharing_a_channel_gets_no_keeper_priority(self):
        self.bind()
        sources.remember(self.c, (2, "Scout 2", "ACG Prolific"),
                         dict(self.profile, id=2, username="Scout 2"), self.now)
        row, = sources.ranked_views(self.db, 23)
        self.assertIsNone(row["owner"])
        self.assertIsNone(row["role"])

    def test_no_sql_lock_held_during_network_fetch(self):
        def read(path, **kw):
            self.assertFalse(self.c.in_transaction)
            self.assertIn("Scout%201", path)
            return self.profile
        stats = sources.refresh_profiles(self.c, [23], 1, lambda: None, fetch=read, wait=lambda n: None)
        self.assertEqual(stats, {"linked": 1})


class Admission(TestCase):
    def test_need_both_halves_and_visible_finish(self):
        rows = [[t, 6*t] for t in range(0, 930, 3)]
        self.assertEqual(full_clock(dict(clock_timeline=rows, clock_complete=True), 6000), [0, 5562])
        for bad in (rows[20:], rows[:-20], [r for r in rows if not 900 <= r[1] < 1800]):
            with self.assertRaises(Withheld):
                full_clock(dict(clock_timeline=bad, clock_complete=True), 6000)

    def test_interpolation_is_not_direct_support(self):
        q = dict(live=5000, complete=4500, player_direct=91000, ball_direct=3100)
        supported(q)
        for change in (dict(live=700), dict(complete=3999), dict(player_direct=14000), dict(ball_direct=10)):
            with self.assertRaises(Withheld):
                supported(dict(q, **change))


class Automation(Library):
    def setUp(self):
        super().setUp()
        dispatch.install(self.c)
        self.c.commit()
        self.views = [dict(vod="123", login="first"), dict(vod="456", login="second")]
        self.result = dict(status="complete", vod="456", start=45, revision="a"*64, login="second")
        for obj, func, value in ((dispatch, "guard", None), (q, "is_fc27_running", False),
                                 (dispatch.intake, "solver_version", "test"),
                                 (dispatch, "obtain", {}), (sources, "ranked_views", self.views)):
            mock = patch.object(obj, func, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def run_worker(self):
        return dispatch.process_next(self.db, self.db.parent/"runs", "full")

    def test_bad_first_angle_automatically_yields_to_verified_second(self):
        for failure in (Withheld("weak radar"), ValueError("unsupported radar layout"),
                        ValueError("Final score mismatch"), scouting_sources.TagsRequired(), OSError()):
            with self.subTest(failure=failure), patch.object(dispatch, "attempt",
                           side_effect=[failure, self.result]) as attempt:
                with self.c:
                    self.c.execute("DELETE FROM scouting_source_checks")
                result = dispatch.process_views(self.db, self.c, 23)
                self.assertEqual(result, self.result)
                self.assertEqual(attempt.call_count, 2)
                self.assertEqual(self.c.execute("SELECT count(*) FROM scouting_source_checks").fetchone()[0], 2)
                accepted = self.c.execute("SELECT vod FROM scouting_source_checks WHERE result='accepted'").fetchall()
                self.assertEqual(accepted, [("456",)])

    def test_restricted_view_is_not_touched_again(self):
        with patch.object(dispatch, "attempt", side_effect=[scouting_sources.NotPublic(), self.result]):
            dispatch.process_views(self.db, self.c, 23)
        self.assertEqual(self.c.execute("SELECT vod_id FROM vod_restricted").fetchall(), [("123",)])
        with patch.object(dispatch, "attempt", return_value=self.result) as attempt:
            dispatch.process_views(self.db, self.c, 23)
            self.assertEqual(attempt.call_count, 1)
            self.assertEqual(attempt.call_args.args[2]["vod"], "456")

    def test_waiting_views_are_bound_to_actual_lineup(self):
        with patch.object(dispatch, "attempt", side_effect=scouting_sources.TagsRequired()) as call:
            with self.assertRaises(scouting_sources.TagsRequired):
                dispatch.process_views(self.db, self.c, 23)
            with self.assertRaises(scouting_sources.SourceRequired):
                dispatch.process_views(self.db, self.c, 23)
            self.assertEqual(call.call_count, 2)
            with self.c:
                self.c.execute("UPDATE player_matches SET username='corrected' WHERE vpg_user_id=3")
            with self.assertRaises(scouting_sources.TagsRequired):
                dispatch.process_views(self.db, self.c, 23)
            self.assertEqual(call.call_count, 4)

    def test_an_existing_verified_report_does_not_issue_another_fetch(self):
        with patch.object(dispatch, "verified_folder", return_value=self.db.parent), \
                patch.object(dispatch, "refresh_existing", return_value=self.result) as offline, \
                patch.object(dispatch, "obtain") as fetch:
            self.assertEqual(self.run_worker()["status"], "DONE")
            fetch.assert_not_called()
            self.assertEqual(offline.call_count, 1)

    def test_queue_releases_lease_and_commits_the_successful_view(self):
        with patch.object(dispatch, "attempt", side_effect=[Withheld("weak radar"), self.result]):
            self.assertEqual(self.run_worker()["status"], "DONE")
        self.assertEqual(self.c.execute("""SELECT status,stream_mode,twitch_channel,vod_id,seek_offset_s,
                         progress_pct FROM vod_processing_queue""").fetchone(),
                         ("DONE", "scouting", "second", "456", 45, 100))
        self.assertEqual(self.c.execute("SELECT count(*) FROM vod_job_leases").fetchone()[0], 0)
        self.assertEqual(self.run_worker()["status"], "IDLE")

    def test_no_registration_when_paused_or_user_excluded(self):
        with patch.object(q, "is_fc27_running", return_value=True):
            self.assertEqual(self.run_worker()["status"], "PAUSED_GAMING")
        with self.c:
            self.c.execute("INSERT INTO scouting_exclusions VALUES(23,'User removal',datetime('now'))")
        self.assertEqual(self.run_worker()["status"], "IDLE")
        self.assertEqual(self.c.execute("SELECT status FROM vod_processing_queue").fetchone()[0], "SKIPPED_DEFAULT")
        self.assertIsNone(self.c.execute("SELECT * FROM scouting_source_checks").fetchone())

    def test_lease_revocation_cannot_publish_done(self):
        def cancel(db, mid, view, progress):
            with self.c:
                self.c.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER'")
            progress(80, "Saving")
            return self.result
        with patch.object(dispatch, "attempt", side_effect=cancel):
            self.assertEqual(self.run_worker()["status"], "CANCELLED")
        self.assertEqual(self.c.execute("SELECT status FROM vod_processing_queue").fetchone()[0], "SKIPPED_USER")

    def test_match_change_during_analysis_is_retried_without_a_grade(self):
        def changed(db, mid, view, progress):
            with self.c:
                self.c.execute("UPDATE fixtures SET home_score=3")
            progress(80, "Publishing")
            return self.result
        with patch.object(dispatch, "attempt", side_effect=changed):
            self.assertEqual(self.run_worker()["status"], "CANCELLED")
        self.assertEqual(self.c.execute("SELECT status FROM vod_processing_queue").fetchone()[0], "QUEUED")
        self.assertIsNone(self.c.execute("SELECT * FROM scouting_source_checks").fetchone())

    def test_recover_after_process_death(self):
        with queue_lease.worker_lock(self.db) as lock:
            with self.c:
                self.c.execute("BEGIN IMMEDIATE")
                queue_lease.Lease(23, self.db.parent).claim(self.c, lock)
            self.assertEqual(self.run_worker()["status"], "IDLE")
        with patch.object(dispatch, "attempt", return_value=self.result):
            self.assertEqual(self.run_worker()["status"], "DONE")

    def test_quality_hold_retries_and_never_appears_as_done(self):
        with patch.object(dispatch, "attempt", side_effect=Withheld("unreliable geometry")):
            self.assertEqual(self.run_worker()["status"], "WAITING_VOD")
            self.assertEqual(self.run_worker()["status"], "IDLE")
        self.assertEqual(self.c.execute("SELECT count(*) FROM scouting_source_checks WHERE result='withheld'").fetchone()[0], 2)

    def test_never_persist_exception_payloads_from_signed_playback(self):
        with patch.object(dispatch, "attempt", side_effect=RuntimeError("https://example.net/?token=secret")):
            self.assertEqual(self.run_worker()["status"], "FAILED")
        self.assertNotIn("secret", str(self.c.execute("SELECT * FROM vod_processing_queue").fetchone()))
