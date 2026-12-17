"""One rolling day of actual service time, including failed source lookups."""


def install(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS vod_dispatch_usage(
        token TEXT PRIMARY KEY,match_id INTEGER NOT NULL,league_slug TEXT NOT NULL,
        tier TEXT NOT NULL,started TEXT NOT NULL,finished TEXT,seconds REAL)""")
    conn.execute('CREATE INDEX IF NOT EXISTS vod_dispatch_recent ON vod_dispatch_usage(finished)')
    # Revocation can come from the Rust queue UI. Use the same trigger for all
    # paths, and charge stale jobs only up to the last observed heartbeat.
    conn.execute("""CREATE TRIGGER IF NOT EXISTS vod_finish_usage AFTER DELETE ON vod_job_leases
        BEGIN
        UPDATE vod_dispatch_usage SET finished=datetime('now'),seconds=max(.1,86400*(
          min(julianday('now'),coalesce(julianday(old.expires_utc,'-45 minutes','+1 second'),julianday('now')))
          -julianday(started))) WHERE token=old.token AND finished IS NULL;
        END""")


def record(conn,job):
    conn.execute("""INSERT INTO vod_dispatch_usage(token,match_id,league_slug,tier,started)
        SELECT ?,match_id,league_slug,
            CASE WHEN priority>=190 THEN 'manual'
                 WHEN julianday(kickoff_utc)<julianday('now','-7 days') THEN 'backfill'
                 ELSE 'recent' END, strftime('%Y-%m-%dT%H:%M:%fZ','now')
        FROM vod_processing_queue WHERE match_id=?""",(job.token,job.mid))


# Both dispatch and replay must see the exact same reviewed source revision.
from pathlib import Path
CURRENT_WINDOW = Path(__file__).with_name("current_window.sql").read_text(encoding="utf8")


def next_ready(conn,screen_only=False,*,linked=()):
    """Call inside the claim transaction. Explicit jobs always take precedence."""
    import json
    return conn.execute(f"""
        WITH used AS (
            SELECT league_slug,tier,SUM(seconds) AS spent FROM vod_dispatch_usage
            WHERE finished>=datetime('now','-1 day') AND tier!='manual' GROUP BY league_slug,tier
        ), budget AS (
            SELECT COALESCE(SUM(CASE WHEN tier='backfill' THEN spent ELSE 0 END),0)
                    < .15*COALESCE(SUM(spent),0) AS reserve FROM used
        ), ready AS (
            SELECT q.*, CASE WHEN julianday(kickoff_utc)<julianday('now','-7 days') THEN 'backfill'
                             ELSE 'recent' END AS tier
            FROM vod_processing_queue q
            WHERE status IN ('QUEUED','WAITING_VOD')
              AND NOT EXISTS (SELECT 1 FROM vod_processing_queue WHERE status='PROCESSING')
              AND (priority>=190 OR league_slug IN (SELECT league_slug FROM leagues WHERE sync_mode='full_vod'))
              AND (priority>=190 OR match_id IN (SELECT match_id FROM fixtures WHERE status='complete' AND is_forfeit=0))
              AND (?=0 OR EXISTS (SELECT 1 FROM match_windows w
                  WHERE {CURRENT_WINDOW} AND NOT EXISTS (SELECT 1 FROM vod_screens s
                      WHERE s.match_id=w.match_id AND s.vod_id=w.vod_id
                      AND s.start_s=max(0,w.start_s-20) AND s.score=w.score)))
              AND (COALESCE(next_retry_utc,'')='' OR julianday(next_retry_utc)<=julianday('now'))
        )
        SELECT q.match_id,q.league_slug,home_team,away_team,home_slug,away_slug,
               score_str,kickoff_utc,attempts,priority,status
        FROM ready q CROSS JOIN budget b LEFT JOIN used u ON u.league_slug=q.league_slug AND q.tier=u.tier
        ORDER BY CASE WHEN priority>=190 THEN 0
                      WHEN lower(q.home_team)='siege' OR lower(q.away_team)='siege' THEN 1
                      WHEN julianday(kickoff_utc) BETWEEN julianday('now','-4 hours') AND julianday('now')
                           AND q.match_id IN (SELECT value FROM json_each(?2)) THEN 2
                      WHEN q.tier='backfill' THEN CASE WHEN b.reserve THEN 3 ELSE 6 END
                      WHEN julianday(kickoff_utc)>=julianday('now','-2 days') THEN 4 ELSE 5 END,
                 CASE WHEN lower(q.home_team)='siege' OR lower(q.away_team)='siege' THEN -julianday(kickoff_utc)
                      WHEN julianday(kickoff_utc)>=julianday('now','-4 hours') THEN -priority ELSE 0 END,
                 CASE WHEN priority>=190 THEN -priority
                      WHEN lower(q.home_team)='siege' OR lower(q.away_team)='siege' THEN -priority
                      ELSE COALESCE(u.spent,0) END,
                 CASE WHEN priority<190 AND q.match_id IN (SELECT value FROM json_each(?2)) THEN 0 ELSE 1 END,
                 CASE WHEN priority<190 AND q.tier='backfill' THEN julianday(kickoff_utc) END,
                 priority DESC,julianday(kickoff_utc) DESC, q.match_id
        LIMIT 1""",(int(screen_only),json.dumps(list(linked)))).fetchone()
