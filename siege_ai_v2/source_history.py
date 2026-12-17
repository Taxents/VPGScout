"""Fixture-scoped playback evidence. Keep signed playback URLs out of durable storage."""
import re
from datetime import datetime, timezone


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS vod_source_history(
        match_id INTEGER NOT NULL, vod_id TEXT NOT NULL, kickoff_utc TEXT NOT NULL,
        score TEXT NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL,
        channel TEXT NOT NULL, offset_s INTEGER NOT NULL, state TEXT NOT NULL,
        checked_utc TEXT NOT NULL, run_id TEXT,
        PRIMARY KEY(match_id,vod_id,kickoff_utc,score,home,away,offset_s))""")


def record(c,job,coverage,run_id=None):
    if not c.in_transaction:
        raise RuntimeError('Source history requires the job transaction')
    job.verify(c)
    job.check_inputs(c)
    row=c.execute("""SELECT match_id,vod_id,kickoff_utc,score_str,home_team,away_team,
                    twitch_channel,seek_offset_s FROM vod_processing_queue WHERE match_id=?""",
                  (job.mid,)).fetchone()
    if not row or not re.fullmatch('[0-9]+',str(row[1] or '')) or not row[6] or row[7] is None:
        return
    key=tuple(row[:6])
    install(c)
    checks=coverage.get('checks') or {}
    confirmed=bool(run_id and row[3] and coverage.get('last_score')==row[3]
                   and all(checks.get(k) is True for k in ('clock','teams','score')))
    previous=c.execute("""SELECT 1 FROM vod_source_history WHERE match_id=? AND vod_id=?
        AND kickoff_utc=? AND score=? AND home=? AND away=? AND state='confirmed'""",key).fetchone()
    stamp=datetime.now(timezone.utc).isoformat()
    if confirmed and not previous:
        c.execute("""UPDATE twitch_channels SET vod_hits=vod_hits+1,updated_utc=?
            WHERE twitch_login=? COLLATE NOCASE""",(stamp,row[6]))
    c.execute("""INSERT INTO vod_source_history VALUES(?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(match_id,vod_id,kickoff_utc,score,home,away,offset_s) DO UPDATE SET
        state=excluded.state,checked_utc=excluded.checked_utc,run_id=excluded.run_id,channel=excluded.channel
        WHERE state!='confirmed' OR excluded.state='confirmed'""",
        (*row,'confirmed' if confirmed else 'unconfirmed',stamp,run_id))


def recent_failures(c,mid):
    # A bad window for one match must never suppress other matches from the stream.
    return {r[0] for r in c.execute("""SELECT h.vod_id FROM vod_source_history h
        JOIN vod_processing_queue q USING(match_id) WHERE h.match_id=? AND h.kickoff_utc=q.kickoff_utc
        AND q.score_str=h.score AND q.home_team=h.home AND q.away_team=h.away
        GROUP BY h.vod_id HAVING max(h.state='confirmed')=0
        AND max(julianday(h.checked_utc))>julianday('now','-6 hours')""",(mid,))}

