"""Find a second public archive without altering the selected fixture or primary replay."""
import sqlite3
from . import auto_queue as q
from .baseline import LAB,read,save,now
from .scheduling import CURRENT_WINDOW


def discover(conn,mid,primary_side,limit=4):
    if primary_side not in (0,1):raise ValueError('Unknown broadcast side')
    row=conn.execute(f"""SELECT q.home_team,q.home_slug,q.away_team,q.away_slug,q.kickoff_utc,
        q.vod_id,q.twitch_channel,q.score_str FROM vod_processing_queue q JOIN match_windows w
        ON q.match_id=w.match_id JOIN fixtures f ON f.match_id=q.match_id
        WHERE q.match_id=? AND {CURRENT_WINDOW}
        AND q.kickoff_utc=f.kickoff_utc AND q.home_team=f.home_team AND q.away_team=f.away_team
        AND q.league_slug=f.league_slug AND q.score_str=f.home_score||'-'||f.away_score
        AND f.status='complete' AND f.is_forfeit=0""",(mid,)).fetchone()
    if not row:raise ValueError('No verified primary replay')
    h,hs,a,az,ko,vod,login,score=row
    team=(a,h)[primary_side]
    roster=conn.execute("""SELECT count(*),count(DISTINCT vpg_user_id),sum(team_name=?),
        sum(team_name=?),min(vpg_user_id) FROM player_matches WHERE match_id=?""",(h,a,mid)).fetchone()
    if tuple(roster[:4])!=(22,22,11,11) or not roster[4] or roster[4]<1:raise ValueError('Unresolved lineup')
    channels=q.gather_linked_twitch_channels(conn,mid,h,hs,a,az,min(11,max(0,limit)),only_team=team)
    channels=[name for name in channels if name.lower()!=str(login).lower()]
    checked=conn.execute("""SELECT count(*) FROM player_matches p JOIN player_stream_checks s USING(vpg_user_id)
        WHERE p.match_id=? AND p.team_name=? AND julianday(s.fetched)>=julianday('now','-1 day')""",(mid,team)).fetchone()[0]
    alt=q.find_matching_twitch_vod(conn,channels,ko,exclude_vods=[vod])
    result=dict(mid=mid,primary_vod=vod,primary_side=primary_side,team=team,score=score,kickoff=ko,
                checked_accounts=checked,channels=len(channels),checked_at=now(),verified=False)
    if alt:
        result.update(status='requires fixture verification',
                      alternate={k:alt[k] for k in ('channel','vod_id','est_offset_s','vod_length_s')})
    elif checked<11:result['status']='incomplete account coverage'
    else:result['status']='no matching public archive found'
    return result


if __name__=='__main__':
    import json
    from contextlib import closing
    root=LAB/'radar-worker'/json.loads((LAB/'radar-worker.json').read_text())['run_id']
    data=json.JSONDecoder().raw_decode((root/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    with closing(read()) as src,closing(sqlite3.connect(':memory:')) as db:
        src.backup(db)
        q.ensure_auto_queue_schema(db)
        mid=data['match_id']
        assert str(db.execute('SELECT vod_id FROM vod_processing_queue WHERE match_id=?',(mid,)).fetchone()[0])==str(data['vod'])
        result=discover(db,mid,data['lobby']['side'],11)
        print(result)
        if result['checked_accounts']==0 and not result['channels']:raise RuntimeError('No account response')
        save(LAB/'alternate-view.json',result)
