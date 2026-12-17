"""Offline replay of a historical 175-match burst in an exclusive new directory.

All HTTP responses are from the archived test. No production data is written.
Run with python -m siege_engine.benchmark_matchday --name baseline01
"""
from argparse import ArgumentParser
from pathlib import Path
from datetime import datetime
import sqlite3, time, subprocess, json, concurrent.futures, threading, hashlib, re
from contextlib import closing
from collections import Counter
from siege_ai_v2 import auto_queue as q, scouting_matchday as md
from siege_ai_v2.baseline import DB,LAB

lab=LAB/'attribution-20261214'
target=(LAB/'engine-v3-20261214/matchday').resolve()
day=lab/'matchday'/DB.name
def get(path):return json.loads(path.read_bytes())
def conn(db):
 c=sqlite3.connect(db,timeout=20);c.row_factory=sqlite3.Row
 q.ensure_auto_queue_schema(c)
 return c

def native_refresh(demo):
 started=time.perf_counter()
 r=subprocess.run([Path(options.exe).resolve(),'--refresh-scouting',demo],capture_output=True,timeout=140,
                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 elapsed=time.perf_counter()-started
 stderr=r.stderr.decode("utf8","replace").strip()
 print("refresh",stderr,r.stdout.decode("utf8","replace").strip(),flush=True)
 r.check_returncode()
 return timing(elapsed,stderr)

def timing(elapsed,stderr):
 # Measure the actual native writer interval. A save can also wait behind
 # another UI writer or checkpoint. Keep the full latency tail separately.
 rows=re.findall(r"Rating refresh ms\. Inputs (\d+), ledger (\d+), cards (\d+), league (\d+), "
                 r"diff (\d+), writer (\d+), changed (\d+), total (\d+)",stderr)
 if len(rows)>1:raise ValueError("Ambiguous native timing")
 costs=dict(zip(("inputs_ms","ledger_ms","cards_ms","league_ms","diff_ms","writer_ms",
                 "changed_rows","native_total_ms"),map(int,rows[0]))) if rows else {}
 return dict(refresh_s=elapsed,**costs)

def passes(result):
 return (result["refresh_s"]<1.5 and 0<=result.get("writer_ms",300)<300
         and result.get("changed_rows",0)>0 and result["busy_failures"]==0
         and result["writers"]==10 and result["commits"]>=100)

def validation_state(c):
 # Every serialized field is under test. Timestamps legitimately advance on
 # changed rows. Preserve both sorts of evidence including NULL and zero.
 result={}
 for table,order in (("player_ratings","username"),("studio_role_rows","username,primary_pos"),
                     ("studio_league_rows","slug,selected,handle"),("studio_assignments","uid,match_id"),
                     ("studio_appearance_index","uid,match_id,name"),("studio_fixture_health","match_id"),
                     ("studio_sample_cache","match_id,uid,username,club")):
  cols=[p[1] for p in c.execute(f"pragma table_info({table})") if p[1]!="updated_utc"]
  if not cols:raise ValueError(f"Missing rating projection {table}")
  digest=hashlib.sha256()
  for row in c.execute(f"SELECT {','.join(cols)} FROM {table} ORDER BY {order}"):
   digest.update(repr(tuple(row)).encode())
  result[table]=digest.hexdigest()
 return result

def rebuild_check(c,demo):
 expected=validation_state(c)
 r=subprocess.run([Path(options.exe).resolve(),'--rebuild-scouting',demo],capture_output=True,timeout=140,
                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
 r.check_returncode()
 actual=validation_state(c)
 mismatch=[t for t,k in expected.items() if actual.get(t)!=k]
 print('full rebuild parity',len(expected),'tables',mismatch,flush=True)
 if mismatch or len(actual)!=7:raise AssertionError(mismatch)
 return actual

def concurrent_refresh(c,demo,operation):
 # Each writer runs until the index transaction actually commits. A fixed
 # number of sleeps could finish every UI save before the writer starts.
 c.execute("CREATE TABLE IF NOT EXISTS studio_ui_probe(id INTEGER PRIMARY KEY,stamp REAL)")
 c.commit()
 before=c.execute("SELECT count(*) FROM studio_ui_probe").fetchone()[0]
 done=threading.Event()
 ready=threading.Barrier(11)
 def save(i):
  with closing(sqlite3.connect(demo,timeout=10))as w:
   ready.wait(30)
   latency=[]
   while len(latency)<10 or not done.is_set():
    started=time.monotonic()
    with w:w.execute("INSERT INTO studio_ui_probe(stamp) VALUES(?)",(started,))
    latency.append((time.monotonic()-started)*1000)
    if len(latency)>=10 and done.wait(.115):break
    if len(latency)<10:time.sleep(.115)
   return latency
 with concurrent.futures.ThreadPoolExecutor(max_workers=10)as pool:
  tasks=[pool.submit(save,i) for i in range(10)]
  try:
   ready.wait(30)
   measurement=operation()
  finally:
   done.set()
  latency=sorted(x for t in tasks for x in t.result())
 n=c.execute("SELECT count(*) FROM studio_ui_probe").fetchone()[0]-before
 p95=latency[(95*n-1)//100]
 print("concurrent saves",n,"p95 ms",round(p95,2),"slowest ms",round(max(latency),2))
 if n!=len(latency) or n<100:raise AssertionError("Not all concurrent UI saves committed")
 # Every SQLite exception propagates from its writer. An incomplete
 # measurement must not acquire a success receipt.
 return dict(writers=10,commits=n,busy_failures=0,p95_ms=p95,slowest_ms=max(latency),
             latencies_ms=latency,**measurement)

def replay_day(date,name,*,limit=36,cards=True):
 demo=target/name/'data'/DB.name
 if (not name or (target/name).resolve().parent!=target or (target/name).exists()
         or not demo.resolve().is_relative_to(target)):raise ValueError('Use a new private benchmark directory')
 demo.parent.mkdir(parents=True,exist_ok=False)
 with closing(sqlite3.connect(day.as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(demo))as dest:
  src.backup(dest)
  dest.execute('pragma journal_mode=WAL')
 folder=lab/'fixture-pages'
 now=datetime.fromisoformat(date+'T22:40:00+00:00')
 with closing(conn(demo))as c:
  ids=[m[0]for m in c.execute("select match_id from fixtures where substr(kickoff_utc,1,10)=? and status='complete' and is_forfeit=0",(date,))]
  if len(set(ids))!=175:raise AssertionError("Incomplete fixture deck")
  eligible=json.dumps(ids)
  pre={m:get0 for m,get0 in c.execute('SELECT match_id,evidence_json FROM lineup_revisions WHERE match_id in (SELECT value FROM json_each(?)) order by observed_utc',(eligible,))}
  expected={m:s for m,s in c.execute('select match_id,state from lineup_health where match_id in (select value from json_each(?))',(eligible,))}
  standings={r['league_slug']:get(folder/(r['league_slug']+'-complete.json'))for r in c.execute("select league_slug from leagues")}
  print('input',len(ids),len(pre),Counter(expected.values()))
  with c:
   for table in ('lineup_checks','lineup_health','lineup_revisions','player_matches','vod_processing_queue'):
    c.execute('DELETE FROM '+table+' WHERE match_id IN(SELECT value FROM json_each(?))',(eligible,))
   c.execute("update fixtures set status='scheduled',data_synced=0,home_score=null,away_score=null where match_id in (select value from json_each(?))",(eligible,))
  calls=[]
  def fetch(path):
   calls.append(path)
   if path.startswith('matches/'):
    mid=int(path.split('/')[1])
    return json.loads(pre[mid])['players' if '/data/' in path else 'meta']
   group=standings[path.split('/')[1]]
   off=int(path.split('offset=')[1])
   return dict(count=len(group),data=group[off:off+30])
  times=[]
  def update():
   measurement=native_refresh(demo)
   times.append(measurement["refresh_s"])
   print('cards',c.execute('select count(*) from player_ratings').fetchone()[0],times[-1])
   return measurement
  if cards:update()
  start=time.monotonic()
  result=md.drain(c,fetch,q._extract_club_name_slug,now,limit=limit)
  print('drain',result,len(calls),flush=True)
  if result['more'] or result['errors'] or result['paused'] or result['checked']!=175:
   raise AssertionError("Matchday did not drain completely")
  ingest=time.monotonic()-start
  if cards and result['checked']:burst=concurrent_refresh(c,demo,update)
  print('elapsed',round(time.monotonic()-start,2),'s','index',times,'calls',len(calls))
  observed={m:s for m,s in c.execute("select match_id,state from lineup_health where match_id in (select value from json_each(?))",(eligible,))}
  print('observed',Counter(observed.values()),'vs expected',Counter((s,observed.get(m))for m,s in expected.items() if observed.get(m)!=s))
  queued=c.execute("select count(*) from vod_processing_queue where match_id in (select value from json_each(?))",(eligible,)).fetchone()[0]
  players=c.execute("select count(*) from player_matches where match_id in (select value from json_each(?))",(eligible,)).fetchone()[0]
  print('queued',queued,'players',players)
  quick=c.execute('pragma quick_check').fetchall()
  if [r[0] for r in quick]!=["ok"]:raise AssertionError("Integrity check failed")
  print('quick',quick[0][0])
  if observed!=expected or len(observed)!=175 or queued!=175 or players!=3340:
   raise AssertionError("Report state, queue or appearance count changed")
  if cards:
   update()
   print('warm',times[-1])
   first=rebuild_check(c,demo) if options.parity else None
   with c:
    correction=c.execute("""SELECT p.rowid,p.match_id,s.uid FROM player_matches p JOIN studio_sample_cache s
        ON p.match_id=s.match_id AND p.vpg_user_id=s.uid
        WHERE p.passes_made>1 AND p.passes_made<30 ORDER BY p.match_id DESC,s.uid LIMIT 1""").fetchone()
    if correction is None:raise AssertionError("A correction must change a rated appearance")
    c.execute("UPDATE player_matches SET passes_made=passes_made+1 WHERE rowid=?",(correction[0],))
    if not c.execute("SELECT 1 FROM studio_changed_fixtures WHERE mid=?",(correction[1],)).fetchone():
     raise AssertionError("Correction did not invalidate its fixture")
    print("corrected one eligible appearance",correction[1],flush=True)
   edited=concurrent_refresh(c,demo,lambda:native_refresh(demo))
   last=rebuild_check(c,demo) if options.parity else None
   if first and first==last:raise AssertionError("Fixture correction had no measured impact")
   report=dict(date=date,fixtures=len(ids),appearances=3340,health=dict(Counter(observed.values())),
               inputs_s=ingest,baseline_s=times[0],burst=burst,no_change_s=times[-1],
               correction=edited,corrected_fixture=correction[1],parity=[first,last],
               client=hashlib.sha256(Path(options.exe).read_bytes()).hexdigest())
   report["passed"]=bool(options.parity and all(passes(item) for item in (burst,edited)))
   (demo.parent.parent/"result.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
   print("timing and exact parity verified",report["passed"])


if __name__=="__main__":
 parser=ArgumentParser()
 parser.add_argument("--name",required=True)
 parser.add_argument("--exe",default="siege-studio/target/release/siege-studio.exe")
 parser.add_argument("--data-only",action="store_true")
 parser.add_argument("--parity",action="store_true")
 options=parser.parse_args()
 replay_day("2026-12-07",options.name,cards=not options.data_only)
