"""Find candidate overlaps on a private copy. No queue dispatch or promotion."""
from contextlib import closing
import sqlite3
from .baseline import read, LAB, now, save
from . import auto_queue as q


def find(conn,mid,primary,login):
    row=conn.execute("""SELECT f.home_team,f.home_slug,f.away_team,f.away_slug,f.kickoff_utc,
        f.home_score||'-'||f.away_score FROM fixtures f JOIN player_matches p USING(match_id)
        WHERE f.match_id=? AND f.status='complete' AND f.is_forfeit=0
        GROUP BY f.match_id HAVING count(*)=22 AND count(DISTINCT p.vpg_user_id)=22
        AND min(p.vpg_user_id)>0 AND sum(p.team_name=f.home_team)=11 AND sum(p.team_name=f.away_team)=11""",(mid,)).fetchone()
    if not row:raise ValueError('Incomplete fixture')
    h,hs,a,az,ko,score=row
    result=dict(mid=mid,clubs=[h,a],score=score,kickoff=ko,primary=primary,verified=False,checks=[])
    for team in (h,a):
        channels=q.gather_linked_twitch_channels(conn,mid,h,hs,a,az,11,only_team=team)
        channels=[s for s in channels if s.casefold()!=login.casefold()]
        alt=q.find_matching_twitch_vod(conn,channels,ko,exclude_vods=[primary])
        checked=conn.execute("""SELECT count(*) FROM player_matches p JOIN player_stream_checks s USING(vpg_user_id)
            WHERE p.match_id=? AND p.team_name=? AND julianday(s.fetched)>=julianday('now','-1 day')""",(mid,team)).fetchone()[0]
        result['checks'].append(dict(team=team,checked=checked,channels=len(channels),
            candidate={k:alt[k] for k in ('channel','vod_id','est_offset_s','vod_length_s')} if alt else None))
    return result


if __name__=='__main__':
    fixtures=[(1658021,'2954983023','ryan2vx'),(1654214,'2954983539','xsb9'),
              (1654206,'2954983539','xsb9'),(1664581,'2953157619','xsb9'),
              (1654800,'2954998150','vpgesports'),(1654863,'2955017247','pulgish')]
    with closing(read()) as src,closing(sqlite3.connect(':memory:')) as db:
        src.backup(db)
        q.ensure_auto_queue_schema(db)
        results=[]
        for args in fixtures:
            r=find(db,*args)
            print(r,flush=True)
            results.append(r)
            save(LAB/'view-pairs.json',dict(at=now(),fixtures=results))
            if any(x['candidate'] for x in r['checks']):break

