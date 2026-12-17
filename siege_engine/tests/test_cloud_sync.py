"""Unit & security tests for VPGScout Zero-Trust Cloud Sync."""
from __future__ import annotations

import json
import sqlite3
import unittest

from siege_engine.cloud.sync import (
    apply_cloud_match,
    build_official_match_payload,
    compute_quality_score,
    ensure_cloud_tables,
    fetch_and_apply_cloud_match,
    should_overwrite_local,
    sync_from_cloud,
    upload_match_to_cloud,
)


def _make_db() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.executescript(
        """
        CREATE TABLE studio_data_version(key TEXT PRIMARY KEY, val INTEGER NOT NULL, updated_utc TEXT NOT NULL);
        INSERT INTO studio_data_version VALUES('cloud_sync_seq', 0, CURRENT_TIMESTAMP);

        CREATE TABLE fixtures(
            match_id INTEGER PRIMARY KEY,
            home_team_id INTEGER,
            away_team_id INTEGER,
            home_score INTEGER,
            away_score INTEGER
        );
        CREATE TABLE match_video_runs(
            match_id INTEGER, revision_sha TEXT, source_key TEXT, source_type TEXT,
            engine_version TEXT, live_ticks INTEGER, supported_ticks INTEGER,
            direct_ticks INTEGER, status TEXT
        );
        CREATE TABLE video_active(match_id INTEGER PRIMARY KEY, revision_sha TEXT);
        CREATE TABLE video_participants(
            match_id INTEGER, revision_sha TEXT, vpg_user_id INTEGER,
            side INTEGER, role_code TEXT, named_ticks INTEGER
        );
        CREATE TABLE team_match_tactics(
            match_id INTEGER, revision_sha TEXT, side INTEGER,
            field_tilt REAL, ppda REAL, line_height_m REAL
        );
        CREATE TABLE ea_match_player_stats(
            ea_match_id TEXT NOT NULL, vpg_match_id INTEGER NOT NULL DEFAULT 0,
            ea_club_id INTEGER NOT NULL DEFAULT 0, vpg_user_id INTEGER NOT NULL DEFAULT 0,
            ea_handle TEXT NOT NULL, ea_pos TEXT NOT NULL DEFAULT '',
            goals INTEGER NOT NULL DEFAULT 0, assists INTEGER NOT NULL DEFAULT 0,
            shots INTEGER NOT NULL DEFAULT 0, passes_made INTEGER NOT NULL DEFAULT 0,
            pass_attempts INTEGER NOT NULL DEFAULT 0, tackles_made INTEGER NOT NULL DEFAULT 0,
            tackle_attempts INTEGER NOT NULL DEFAULT 0, saves INTEGER NOT NULL DEFAULT 0,
            rating REAL NOT NULL DEFAULT 0.0, match_ts INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(ea_match_id, ea_handle)
        );
        CREATE TABLE player_avatar_aliases(
            alias_key TEXT NOT NULL, vpg_user_id INTEGER NOT NULL,
            club_slug TEXT NOT NULL DEFAULT '', season TEXT NOT NULL DEFAULT '',
            proof_type TEXT NOT NULL, proof_match_id INTEGER NOT NULL DEFAULT 0,
            confidence REAL NOT NULL DEFAULT 0.9, user_confirmed INTEGER NOT NULL DEFAULT 0,
            revoked INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(alias_key, vpg_user_id, club_slug, season)
        );

        -- Private user tables that MUST NEVER be touched or leaked
        CREATE TABLE shortlists(vpg_user_id INTEGER PRIMARY KEY, notes TEXT);
        CREATE TABLE club_contracts(vpg_user_id INTEGER PRIMARY KEY, salary TEXT);
        INSERT INTO shortlists VALUES(101, 'TOP SECRET TARGET shortlist note');
        INSERT INTO club_contracts VALUES(101, 'PRIVATE CONTRACT 500k');

        INSERT INTO fixtures VALUES(1658025, 10, 20, 3, 1);
        INSERT INTO match_video_runs VALUES(
            1658025, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
            'C:\\Users\\taxen\\Videos\\local_recording.mp4', 'local_file',
            '6.0.0', 4200, 3900, 3500, 'PUBLISHED'
        );
        INSERT INTO video_active VALUES(1658025, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa');
        INSERT INTO video_participants VALUES
            (1658025, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 101, 0, 'ST', 2500),
            (1658025, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 202, 1, 'CB', 2100);
        INSERT INTO team_match_tactics VALUES
            (1658025, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 0, 62.5, 8.4, 54.0),
            (1658025, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 1, 37.5, 14.2, 41.0);
        INSERT INTO ea_match_player_stats VALUES
            ('ea-999', 1658025, 99, 101, 'Nien_Pro', 'ST', 2, 1, 5, 22, 26, 1, 2, 0, 8.8, 1765900000);
        INSERT INTO player_avatar_aliases VALUES
            ('Nien_Pro', 101, 'siege', 's20', 'vpg_stat_reconciled', 1658025, 0.98, 0, 0);
        """
    )
    return c


class TestCloudSync(unittest.TestCase):
    def test_public_only_payload_strips_local_paths_and_private_tables(self):
        c = _make_db()
        payload = build_official_match_payload(c, 1658025, device_id="dev-abc")
        raw = json.dumps(payload).lower()

        self.assertEqual(payload["match_id"], 1658025)
        self.assertEqual(payload["engine_version"], "6.0.0")
        self.assertIsNone(payload["video_url"])  # Local Windows path MUST be stripped
        self.assertTrue(payload["ea_verified"])
        self.assertEqual(len(payload["ea_stats"]), 1)
        self.assertEqual(len(payload["aliases"]), 1)
        self.assertNotIn("shortlist", raw)
        self.assertNotIn("contract", raw)
        self.assertNotIn("c:\\", raw)
        self.assertNotIn("taxen", raw)

    def test_monotonic_anti_downgrade_rules(self):
        # Newer engine always wins
        self.assertTrue(should_overwrite_local("5.2.0", 0.95, "6.0.0", 0.50))
        # Older engine is ALWAYS rejected
        self.assertFalse(should_overwrite_local("6.0.0", 0.40, "5.2.0", 0.99))
        # Same engine requires +0.01 improvement
        self.assertFalse(should_overwrite_local("6.0.0", 0.80, "6.0.0", 0.805))
        self.assertFalse(should_overwrite_local("6.0.0", 0.80, "6.0.0", 0.50))
        self.assertTrue(should_overwrite_local("6.0.0", 0.80, "6.0.0", 0.85))

    def test_upload_and_sync_roundtrip_preserves_private_data(self):
        c_up = _make_db()
        captured = {}

        def fake_post(url, body, headers, timeout):
            captured["url"] = url
            captured["body"] = json.loads(body.decode("utf-8"))
            return 200, json.dumps({"ok": True, "accepted": True, "sync_seq": 7}).encode("utf-8")

        res = upload_match_to_cloud(
            c_up,
            1658025,
            base_url="https://vpgscout-cloud.example.workers.dev",
            http_post=fake_post,
        )
        self.assertTrue(res["accepted"])
        self.assertEqual(res["sync_seq"], 7)

        # Second client syncs from cloud
        c_down = sqlite3.connect(":memory:")
        c_down.executescript(
            """
            CREATE TABLE studio_data_version(key TEXT PRIMARY KEY, val INTEGER NOT NULL, updated_utc TEXT NOT NULL);
            INSERT INTO studio_data_version VALUES('cloud_sync_seq', 0, CURRENT_TIMESTAMP);
            CREATE TABLE ea_match_player_stats(
                ea_match_id TEXT NOT NULL, vpg_match_id INTEGER NOT NULL DEFAULT 0,
                ea_club_id INTEGER NOT NULL DEFAULT 0, vpg_user_id INTEGER NOT NULL DEFAULT 0,
                ea_handle TEXT NOT NULL, ea_pos TEXT NOT NULL DEFAULT '',
                goals INTEGER NOT NULL DEFAULT 0, assists INTEGER NOT NULL DEFAULT 0,
                shots INTEGER NOT NULL DEFAULT 0, passes_made INTEGER NOT NULL DEFAULT 0,
                pass_attempts INTEGER NOT NULL DEFAULT 0, tackles_made INTEGER NOT NULL DEFAULT 0,
                tackle_attempts INTEGER NOT NULL DEFAULT 0, saves INTEGER NOT NULL DEFAULT 0,
                rating REAL NOT NULL DEFAULT 0.0, match_ts INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(ea_match_id, ea_handle)
            );
            CREATE TABLE player_avatar_aliases(
                alias_key TEXT NOT NULL, vpg_user_id INTEGER NOT NULL,
                club_slug TEXT NOT NULL DEFAULT '', season TEXT NOT NULL DEFAULT '',
                proof_type TEXT NOT NULL, proof_match_id INTEGER NOT NULL DEFAULT 0,
                confidence REAL NOT NULL DEFAULT 0.9, user_confirmed INTEGER NOT NULL DEFAULT 0,
                revoked INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(alias_key, vpg_user_id, club_slug, season)
            );
            """
        )

        def fake_get(url, headers, timeout):
            return 200, json.dumps({
                "ok": True,
                "matches": [
                    {
                        "match_id": 1658025,
                        "sync_seq": 7,
                        "engine_version": "6.0.0",
                        "quality_score": 0.95,
                        "payload": captured["body"],
                    }
                ],
            }).encode("utf-8")

        sync_res = sync_from_cloud(
            c_down,
            base_url="https://vpgscout-cloud.example.workers.dev",
            http_get=fake_get,
        )
        self.assertTrue(sync_res["ok"])
        self.assertEqual(sync_res["applied"], 1)
        self.assertEqual(sync_res["next_seq"], 7)

        # Verify synced data landed in cloud_master_matches, ea_match_player_stats, and aliases
        self.assertEqual(c_down.execute("SELECT COUNT(*) FROM cloud_master_matches").fetchone()[0], 1)
        self.assertEqual(c_down.execute("SELECT COUNT(*) FROM ea_match_player_stats").fetchone()[0], 1)
        self.assertEqual(c_down.execute("SELECT COUNT(*) FROM player_avatar_aliases").fetchone()[0], 1)
        self.assertEqual(
            c_down.execute("SELECT val FROM studio_data_version WHERE key='cloud_sync_seq'").fetchone()[0],
            7,
        )

        # Attempt downgrade from an older engine version -> must be rejected locally
        stale = {
            "match_id": 1658025,
            "sync_seq": 8,
            "engine_version": "5.1.0",
            "quality_score": 0.99,
            "payload": dict(captured["body"], engine_version="5.1.0"),
        }
        self.assertFalse(apply_cloud_match(c_down, stale))

    def test_cloud_disabled_when_url_unset(self):
        c = _make_db()
        res = upload_match_to_cloud(c, 1658025, base_url="")
        self.assertTrue(res["skipped"])
        sres = sync_from_cloud(c, base_url="")
        self.assertTrue(sres["skipped"])

    def test_fetch_and_apply_cloud_match_skips_gpu_only_when_same_or_newer_and_high_quality(self):
        c_src = _make_db()
        payload = build_official_match_payload(c_src, 1658025, device_id="pc1")
        c_pc2 = sqlite3.connect(":memory:")

        # 1. Older engine version in cloud -> returns None (PC2 should reprocess & upgrade)
        def old_ver_get(url, headers, timeout):
            return 200, json.dumps({
                "ok": True,
                "match_id": 1658025,
                "sync_seq": 3,
                "engine_version": "5.2.0",
                "payload": dict(payload, engine_version="5.2.0"),
            }).encode("utf-8")

        self.assertIsNone(
            fetch_and_apply_cloud_match(
                c_pc2, 1658025, min_engine_version="6.0.0",
                base_url="https://vpgscout-cloud.example.workers.dev",
                http_get=old_ver_get,
            )
        )

        # 2. Same version (6.0.0) & high quality in cloud -> returns hit (skips GPU!)
        calls = {"n": 0}
        def same_ver_get(url, headers, timeout):
            calls["n"] += 1
            return 200, json.dumps({
                "ok": True,
                "match_id": 1658025,
                "sync_seq": 4,
                "engine_version": "6.0.0",
                "payload": payload,
            }).encode("utf-8")

        hit = fetch_and_apply_cloud_match(
            c_pc2, 1658025, min_engine_version="6.0.0",
            base_url="https://vpgscout-cloud.example.workers.dev",
            http_get=same_ver_get,
        )
        self.assertIsNotNone(hit)
        self.assertEqual(hit["engine_version"], "6.0.0")
        self.assertFalse(hit["cached"])
        self.assertEqual(calls["n"], 1)

        # 3. Second check hits local cache with ZERO network calls
        hit2 = fetch_and_apply_cloud_match(
            c_pc2, 1658025, min_engine_version="6.0.0",
            base_url="https://vpgscout-cloud.example.workers.dev",
            http_get=same_ver_get,
        )
        self.assertIsNotNone(hit2)
        self.assertTrue(hit2["cached"])
        self.assertEqual(calls["n"], 1)


if __name__ == "__main__":
    unittest.main()
