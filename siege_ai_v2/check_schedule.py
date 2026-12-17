"""Dry run dispatch decisions against a database copy and a continuously busy synthetic night."""
from contextlib import closing
import sqlite3,time
from collections import Counter
from .baseline import LAB,read,save
from .auto_queue import ensure_auto_queue_schema
from .scheduling import next_ready


def simulate(conn,n):
    tiers=Counter()
    leagues=Counter()
    seconds=Counter()
    order=[]
    start=time.perf_counter()
    for i in range(n):
        row=next_ready(conn)
        if not row:break
        mid,league,*_=row
        tier=conn.execute("""SELECT CASE WHEN priority>=190 THEN 'manual'
            WHEN julianday(kickoff_utc)<julianday('now','-7 days') THEN 'backfill' ELSE 'recent' END
            FROM vod_processing_queue WHERE match_id=?""",(mid,)).fetchone()[0]
        # Variable service times, not an inference benchmark.
        duration=(24,227,71,146,69,391,103)[i%7]
        tiers[tier]+=duration
        seconds[league]+=duration
        leagues[league]+=1
        order.append((mid,league,tier,duration))
        conn.execute("""INSERT INTO vod_dispatch_usage VALUES (?,?,?,?,datetime('now'),datetime('now'),?)""",
                     ('sim-'+str(i),mid,league,tier,duration))
        conn.execute("UPDATE vod_processing_queue SET status='REVIEW' WHERE match_id=?",(mid,))
    return dict(count=len(order),distinct=len(set(row[0] for row in order)),seconds=dict(tiers),
        backfill_share=tiers['backfill']/max(1,tiers['backfill']+tiers['recent']),
        dispatch_s=time.perf_counter()-start,by_league=dict(leagues),service_s=dict(seconds),first=order[:12])


def busy(c):
    c.executescript("""
        CREATE TABLE leagues(league_slug TEXT PRIMARY KEY,sync_mode TEXT);
        CREATE TABLE fixtures(match_id INTEGER PRIMARY KEY,status TEXT,is_forfeit INTEGER);
    """)
    ensure_auto_queue_schema(c)
    for i in range(10):
        slug=f'league-{i+1}'
        c.execute('INSERT INTO leagues VALUES(?,?)',(slug,'full_vod'))
        for j in range(100):
            mid=i*100+j+1
            c.execute("INSERT INTO fixtures VALUES(?,'complete',0)",(mid,))
            c.execute("""INSERT INTO vod_processing_queue(match_id,league_slug,kickoff_utc,priority)
                VALUES(?,?,datetime('now',?),?)""",(mid,slug,'-1 hour' if j<60 else f'-{j} days',
                200 if mid==97 else (100 if i==0 else 55)))
    c.commit()


def check():
    with closing(sqlite3.connect(':memory:')) as c:
        busy(c)
        simulation=simulate(c,188)
        if (simulation['first'][0][0]!=97 or len(simulation['by_league'])!=10 or simulation['distinct']!=188
                or not .13<simulation['backfill_share']<.18):
            raise ValueError(simulation)
    with closing(read()) as src,closing(sqlite3.connect(':memory:')) as c:
        src.backup(c)
        ensure_auto_queue_schema(c)
        actual=simulate(c,188)
    report=dict(method='Dispatch simulation only, no API requests or video',busy=simulation,inventory=actual)
    save(LAB/'dispatch-check.json',report)
    for name in ('busy','inventory'):
        d=report[name]
        print(name,d['count'],d['distinct'],d['backfill_share'],d['dispatch_s'],d['by_league'])


if __name__=='__main__':check()
