"""Automated Golden Ground-Truth Benchmark Harness for Siege Engine (Phase 5).

Scores the live SQLite database against exact VPG/EA match ground truth (`fixtures` +
`player_matches`) on every commit so accuracy regressions are caught immediately.

Usage:
    python -m siege_engine.benchmarks.golden_suite --db siege-studio/dist/data/vpg_intelligence.sqlite
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3


def evaluate_db(db_path: str | Path) -> dict:
    p = Path(db_path)
    c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    try:
        active = c.execute(
            """SELECT a.match_id, a.revision_sha, COALESCE(f.home_score,0), COALESCE(f.away_score,0),
                      r.live_ticks, r.supported_ticks, r.direct_ticks
               FROM video_active a
               JOIN match_video_runs r USING(match_id, revision_sha)
               JOIN fixtures f ON f.match_id = a.match_id"""
        ).fetchall()

        vpg_goals = vid_goals = 0
        vpg_shots = vid_shots = 0
        vpg_passes = vid_passes = 0
        total_events = credited_events = 0
        exact_goal_matches = 0
        goal_abs_err = 0
        cred_uids_sum = 0
        supp_pct_sum = 0.0

        for mid, rev, hs, as_, live, supp, _ in active:
            mg = int(hs) + int(as_)
            srow = c.execute(
                "SELECT SUM(COALESCE(shots,0)), SUM(COALESCE(passes_made,0)) "
                "FROM player_matches WHERE match_id=? AND is_forfeit=0",
                (mid,),
            ).fetchone()
            ms = int((srow[0] if srow else 0) or 0)
            mp = int((srow[1] if srow else 0) or 0)

            evs = c.execute(
                "SELECT event_type, outcome FROM video_events WHERE match_id=? AND revision_sha=?",
                (mid, rev),
            ).fetchall()
            eg = sum(1 for k, o in evs if k == "shot" and o == "success")
            es = sum(1 for k, _ in evs if k == "shot")
            ep = sum(1 for k, o in evs if k == "pass" and o == "success")

            cred_ev, cred_u = c.execute(
                """SELECT COUNT(DISTINCT c2.event_id), COUNT(DISTINCT c2.vpg_user_id)
                   FROM video_credits c2
                   JOIN video_events e ON e.event_id = c2.event_id
                   WHERE e.match_id=? AND e.revision_sha=? AND c2.withheld=0""",
                (mid, rev),
            ).fetchone()

            vpg_goals += mg
            vid_goals += eg
            vpg_shots += ms
            vid_shots += es
            vpg_passes += mp
            vid_passes += ep
            total_events += len(evs)
            credited_events += int(cred_ev or 0)
            cred_uids_sum += int(cred_u or 0)
            if eg == mg:
                exact_goal_matches += 1
            goal_abs_err += abs(eg - mg)
            supp_pct_sum += (100.0 * supp / live) if live else 0.0

        n = max(1, len(active))
        total_runs = c.execute("SELECT COUNT(*) FROM match_video_runs").fetchone()[0]
        failed_q = c.execute("SELECT COUNT(*) FROM vod_processing_queue WHERE status='FAILED'").fetchone()[0]
        review_orient = c.execute(
            "SELECT COUNT(*) FROM studio_video_jobs WHERE state='REVIEW' AND detail LIKE '%Participant sides unresolved%'"
        ).fetchone()[0]

        return {
            "active_matches": len(active),
            "total_runs": int(total_runs),
            "failed_queue_jobs": int(failed_q),
            "review_orientation_blocked": int(review_orient),
            "goal_exact_match_rate": round(exact_goal_matches / n, 4),
            "goal_mae": round(goal_abs_err / n, 3),
            "goal_recall": round(vid_goals / max(1, vpg_goals), 4),
            "shot_recall": round(vid_shots / max(1, vpg_shots), 4),
            "pass_recall": round(vid_passes / max(1, vpg_passes), 4),
            "credited_event_rate": round(credited_events / max(1, total_events), 4),
            "mean_credited_players_per_match": round(cred_uids_sum / n, 2),
            "mean_radar_support_pct": round(supp_pct_sum / n, 2),
        }
    finally:
        c.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Siege Engine Golden Ground-Truth Benchmark")
    ap.add_argument("--db", default="siege-studio/dist/data/vpg_intelligence.sqlite")
    args = ap.parse_args()
    report = evaluate_db(args.db)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
