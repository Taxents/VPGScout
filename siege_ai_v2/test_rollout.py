"""Offline unit, crash recovery, workload and real-fixture integration checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main,skipUnless
from unittest.mock import patch
import json,os,sqlite3,subprocess,sys,time
from .review_store import Store,LeaseLost
from .baseline import LAB,ROOT
from .review_report import apply_edits,summarize,clock_at
from .lineups import stage
from .windows import evaluate

class ImportTests(TestCase):
    def setUp(self):
        self.f=('L','S20','2026-11-01','A','B','a','b',1,0)
        self.m=dict(id=7,status='complete',home_score=1,away_score=0,home_id=44,away_id=55,
                    home_name=' A ',away_name='B',league_slug='L',season=20)
        self.rows=[dict(match_id=7,user_id=i+1,username=f'u{i}',team_id=44 if i<11 else 55) for i in range(22)]
    def test_strict(self):
        state,rows=stage(7,self.f,self.m,self.rows)
        self.assertEqual((state,len(rows),rows[0][6]),('complete',22,'A'))
    def test_incomplete(self):
        for data,expected in [(self.rows[:11],'partial'),([],'empty'),(None,'unavailable')]:
            self.assertEqual(stage(7,self.f,self.m,data)[0],expected)
    def test_conflicts(self):
        for replace,status in [(dict(team_id=99),'club_conflict'),(dict(user_id=0),'identity_conflict'),
            (dict(user_id=2),'identity_conflict'),(dict(username='U1'),'identity_conflict'),
            (dict(match_id=88),'fixture_conflict')]:
            rows=[dict(self.rows[0],**replace),*self.rows[1:]]
            self.assertEqual(stage(7,self.f,self.m,rows),(status,[]))
        self.assertEqual(stage(7,self.f,dict(self.m,away_score=9),self.rows)[0],'revision_conflict')

class StoreTests(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.path=Path(self.tmp.name)/'test.sqlite'
        self.s=Store(self.path)
        self.files=[dict(duration=60,sha256='x')]
        self.run=self.s.register(1,self.files,{},seconds=30)
    def tearDown(self):
        self.s.close()
        self.tmp.cleanup()
    def test_splits(self):
        with self.assertRaises(ValueError):self.s.register(1,self.files,{},'test')
        with self.assertRaises(ValueError):self.s.register(2,self.files,{},'test')
    def test_crash_recovery(self):
        first=self.s.claim(self.run)
        self.s.finish(first,[{'s':0}],.1)
        # Controlled crash of our test subprocess only, after SQLite has committed its lease.
        script="from siege_ai_v2.review_store import Store;import os,sys;s=Store(sys.argv[1]);assert s.claim(sys.argv[2],ttl=.1)['part']==1;os._exit(37)"
        proc=subprocess.run([sys.executable,'-c',script,str(self.path),self.run],cwd=ROOT,timeout=30)
        self.assertEqual(proc.returncode,37)
        time.sleep(.15)
        job=self.s.claim(self.run)
        self.assertEqual((job['part'],job['attempts']),(1,1))
        self.s.finish(job,[{'s':32}],.1)
        self.assertEqual([o['s'] for o in self.s.observations(self.run)],[0,32])
        self.assertIsNone(self.s.claim(self.run))
    def test_cancel_fence_and_ownership(self):
        job=self.s.claim(self.run)
        with self.assertRaises(ValueError):self.s.finish(job,[{'s':30}],1.)
        self.s.pause(self.run)
        with self.assertRaises(LeaseLost):self.s.finish(job,[],1.)
        self.assertIsNone(self.s.claim(self.run))
        self.s.resume(self.run)
        new=self.s.claim(self.run)
        self.assertNotEqual(job['lease'],new['lease'])
        with self.assertRaises(LeaseLost):self.s.heartbeat(job)
        with self.assertRaises(ValueError):self.s.publish(self.run,0,{})
    def test_correction(self):
        for _ in range(2):self.s.finish(self.s.claim(self.run),[],1)
        rows=[dict(id='A',before=0,after=1,s=5)]
        players=[dict(uid=1,side=0),dict(uid=2,side=1)]
        patch=dict(id='A',state='regain',winner=1,reason='test')
        changes=dict(run=self.run,revision=0,edits=[patch])
        with self.assertRaises(ValueError):apply_edits(self.s,self.run,rows,players,changes)
        patch['winner']=2
        apply_edits(self.s,self.run,rows,players,changes)
        with self.assertRaises(ValueError):apply_edits(self.s,self.run,rows,players,changes)
        with self.assertRaises(ValueError):self.s.publish(self.run,0,{})
        self.s.publish(self.run,1,dict(count=1))
        self.s.publish(self.run,1,dict(count=1))
        with self.assertRaises(ValueError):self.s.publish(self.run,1,dict(count=2))
    def test_peak_night_scheduler(self):
        start=time.monotonic()
        for i in range(2,190):
            files=[dict(duration=480,sha256=f'{i}a'),dict(duration=493,sha256=f'{i}b')]
            run=self.s.register(i,files,{})
            while (j:=self.s.claim(run)):
                self.s.finish(j,[dict(s=j['start'])],1)
            self.s.publish(run,0,{'test':i})
        self.assertEqual(self.s.db.execute("select count(*) from chunks where status='done'").fetchone()[0],188*33)
        self.assertEqual(self.s.db.execute('select count(*) from reports').fetchone()[0],188)
        print(f"188 simulated jobs, 6204 chunks, SQLite only: {time.monotonic()-start:.2f}s")
    def test_clock_gap(self):
        self.assertIsNone(clock_at([[0,100],[25,300]],12))
        self.assertEqual(clock_at([[0,100],[4,124]],2),'1:52')
    def test_multigame(self):
        anchors=[[base+i,6*i,h,a,(1,0)] for base,h,a in [(0,'ACG','DP'),(1050,'XY','ZZ')] for i in range(0,900,4)]
        windows=evaluate(anchors,dict(home_team='ACG',away_team='DP',home_score=1,away_score=0))
        self.assertEqual([w['missing'] for w in windows],[[],['teams']])

@skipUnless((LAB/'review.json').exists(),'local development fixture required')
class PilotTests(TestCase):
    def test_corrected_source_dispatch(self):
        from . import auto_queue as queue
        from .bind_window import bind
        from .baseline import read
        from .coverage import FrameStore
        source=json.loads((LAB/'archive-2954983023-4950.json').read_text(encoding="utf8"))
        with TemporaryDirectory() as temp:
            path=Path(temp)/'check.sqlite'
            c=sqlite3.connect(path)
            c.row_factory=sqlite3.Row
            src=read()
            src.backup(c)
            src.close()
            c.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER'")
            c.execute("""UPDATE vod_processing_queue SET status='REVIEW',priority=200,
                         vod_id=?,twitch_channel='test' WHERE match_id=?""",(source['vod'],source['mid']))
            c.commit()
            w=bind(c,source,('ATL','SG'),True)['window']
            c.close()
            self.assertEqual((w['start'],w['end'],w['score']),(4990,5862,'0-1'))
            with patch.object(queue,'is_fc27_running',return_value=False), \
                 patch.object(queue,'resolve_twitch_hls_url',return_value=('stub',720)), \
                 patch.object(queue,'probe_live_kickoff_offset_hls',side_effect=AssertionError('unexpected probe')), \
                 patch.object(queue,'stream_hls_slice_to_memory',side_effect=InterruptedError()) as stream:
                status=queue.process_next_queued_match(path)
            self.assertEqual(status['status'],'CANCELLED')
            self.assertEqual(stream.call_args.kwargs['start_s'],4970)
            self.assertEqual(stream.call_args.kwargs['duration_s'],927)
    def test_wrong_game(self):
        source=json.loads((LAB/'archive-2954983023-1500.json').read_text(encoding="utf8"))
        windows=evaluate(source['anchors'],dict(home_team='ATLANTICO CF',away_team='Siege',
                home_score=0,away_score=1),('ATL','SG'),source['step'])
        other=next(w for w in windows if w['start']<3795<w['end'])
        self.assertEqual(other['score'],'7-1')
        self.assertIn('score',other['missing'])
        self.assertIn('teams',other['missing'])
        self.assertFalse(any(not w['missing'] for w in windows))

    def test_real_partial_lineup_keeps_good_rows(self):
        from .lineups import hydrate,FIELDS
        path=next(p for p in (LAB/'sample').glob('*.json')
                  if len(json.loads(p.read_text(encoding='utf8'))['players'])==22)
        obj=json.loads(path.read_text(encoding='utf8'))
        meta=obj['meta']
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript("""CREATE TABLE fixtures(match_id,league_slug,season,kickoff_utc,home_team,away_team,
            home_slug,away_slug,home_score,away_score,home_formation,away_formation,data_synced);
            CREATE TABLE vod_processing_queue(match_id,home_slug,away_slug);
            CREATE TABLE player_matches("""+','.join(FIELDS)+");")
        c.execute('INSERT INTO fixtures VALUES(?,?,?,?,?,?,?,?,?,?,NULL,NULL,0)',tuple(meta[k] for k in
                 ('id','league_slug','season','datetime','home_name','away_name','home_slug','away_slug','home_score','away_score')))
        for n in (22,11,0):
            self.assertEqual(hydrate(c,meta['id'],lambda p:obj['players'][:n] if p.endswith('/data/') else meta),n==22)
            self.assertEqual(c.execute("select count(*) from player_matches").fetchone()[0],22)

    def test_reconciliation(self):
        r=json.loads((LAB/'review.json').read_text(encoding='utf8'))
        t,p=summarize(r['events'],r['players'])
        self.assertEqual(t,r['teams'])
        self.assertEqual(len(p),22)
        self.assertTrue(all(e['id'] not in t[e['after']]['won'] for e in r['events'] if e['state']!='regain'))
        self.assertEqual(len({e['id'] for e in r['events']}),len(r['events']))
    def test_scoreboard(self):
        info=json.loads((LAB/'pilot.json').read_text(encoding='utf8'))
        self.assertEqual([x['score'] for x in info['changes']],['1-0','1-1','2-1'])
        self.assertEqual(info['coverage']['clock_bins'],9)

if __name__=='__main__':main()
