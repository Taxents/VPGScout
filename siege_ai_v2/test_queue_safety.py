"""Production queue races and scoreboard-kit checks, without network or live writes."""
import sqlite3,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from . import auto_queue
from .queue_lease import Lease,LostLease
from .pipeline import _persist_vod_player_stats_sqlite
from .kit_evidence import stripes,consensus,assignment
from .ball_data import read
from .baseline import LAB


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.db=self.root/'test.sqlite'
        self.c=sqlite3.connect(self.db)
        self.addCleanup(self.c.close)
        auto_queue.ensure_auto_queue_schema(self.c)
        self.c.execute("INSERT INTO vod_processing_queue(match_id,home_team,away_team) VALUES(15,'H','A')")
        self.c.commit()
        self.name='auto_15_h_vs_a'

    def claim(self):
        job=Lease(15,self.root)
        with self.c:
            self.c.execute('BEGIN IMMEDIATE')
            job.claim(self.c)
        return job

    def stage(self,job,body):
        folder=job.stage/self.name
        folder.mkdir(parents=True)
        (folder/'match_analysis.json').write_text(body)

    def publish(self,job):
        _persist_vod_player_stats_sqlite(self.db,self.name,{},dict(verified=False),[],'H','A',
            match_id=15,queue_job=job,benchmarks=dict(events_total=3,motifs_discovered=1))

    def test_skip_and_reclaim_cannot_publish_late(self):
        stale=self.claim()
        self.stage(stale,'stale')
        with self.assertRaises(LostLease):self.claim()
        self.c.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER'")
        self.c.commit()
        with self.assertRaises(LostLease):stale.update(self.c,status='QUEUED')
        self.assertEqual(self.c.execute('SELECT count(*) FROM vod_job_leases').fetchone()[0],0)
        self.c.execute("UPDATE vod_processing_queue SET status='QUEUED'")
        self.c.commit()
        active=self.claim()
        with self.assertRaises(LostLease):self.publish(stale)
        with self.assertRaises(LostLease):stale.update(self.c,progress_pct=99)
        self.assertEqual(self.c.execute('SELECT count(*) FROM vod_runs_meta').fetchone()[0],0)
        self.assertFalse((self.root/self.name).exists())
        self.stage(active,'accepted')
        self.publish(active)
        self.assertTrue(active.completed)
        self.assertEqual(self.c.execute('SELECT status,run_id FROM vod_processing_queue').fetchone(),('REVIEW',self.name))
        self.assertEqual((self.root/self.name/'match_analysis.json').read_text(),'accepted')
        with self.assertRaises(LostLease):self.publish(active)

    def test_expiry_blocks_heartbeat(self):
        job=self.claim()
        self.c.execute("UPDATE vod_job_leases SET expires_utc='2000-01-01'")
        self.c.commit()
        with self.assertRaises(LostLease):job.update(self.c,progress_pct=40)

    def test_revision_changed_mid_analysis(self):
        self.c.executescript("""
            CREATE TABLE fixtures(match_id,home_team,away_team,status,is_forfeit,home_score,away_score,kickoff_utc);
            CREATE TABLE player_matches(match_id,vpg_user_id,username,team_name,position,position_idx,team_formation,is_forfeit);
            INSERT INTO player_matches VALUES(15,100,'one','H','GK',0,'442',0);
        """)
        job=self.claim()
        job.bind_inputs(self.c)
        self.stage(job,'wrong lineup')
        self.c.execute("UPDATE player_matches SET vpg_user_id=101")
        self.c.commit()
        with self.assertRaisesRegex(InterruptedError,'lineup changed'):self.publish(job)
        self.assertFalse((self.root/self.name).exists())
        self.assertEqual(self.c.execute('select count(*) from vod_runs_meta').fetchone()[0],0)
        job.update(self.c,status='QUEUED')

    def test_commit_error_restores_old_report(self):
        job=self.claim()
        self.stage(job,'new')
        dest=self.root/self.name
        dest.mkdir()
        (dest/'match_analysis.json').write_text('prior')
        with self.assertRaises(OSError),self.c:
            self.c.execute('BEGIN IMMEDIATE')
            with job.publishing(self.c,self.name,True,dict(events_total=1,motifs_discovered=2)):
                raise OSError('simulated disk failure')
        self.assertEqual((dest/'match_analysis.json').read_text(),'prior')
        self.assertEqual(self.c.execute('SELECT status FROM vod_processing_queue').fetchone()[0],'PROCESSING')
        self.publish(job)
        self.assertEqual((dest/'match_analysis.json').read_text(),'new')
        self.assertEqual((self.root/'.previous'/job.token/self.name/'match_analysis.json').read_text(),'prior')

    def test_cache_integrity_and_lifecycle(self):
        from .camera_resume import Chunks
        from .stage2_detectors import DetectedBox
        def cache(job,key=b'v1',sample=b'frame',mask=True):
            return Chunks(self.db,job,SimpleNamespace(hashes=[sample]),[mask],key,'ball')
        job=self.claim()
        p=[[DetectedBox(1.,2.,3.,4.,.95,'player',(2.,4.))]]
        camera=SimpleNamespace(rows=[[[2,3,.8]]],icons=[[]],weights='ball',error=None)
        first=cache(job)
        first.save(0,p,[[]],camera)
        self.assertIsNone(cache(job,key=b'v2').restore(0,1))
        self.assertIsNone(cache(job,sample=b'other').restore(0,1))
        self.assertIsNone(cache(job,mask=False).restore(0,1))
        self.assertIsNone(first.restore(0,2))
        with self.c:self.c.execute("UPDATE vod_camera_chunks SET payload=x'01'")
        self.assertIsNone(first.restore(0,1))
        first.save(0,p,[[]],camera)
        job.update(self.c,status='QUEUED')
        new=self.claim()
        with self.assertRaises(LostLease):first.save(0,[[]],[[]],camera)
        self.assertEqual(cache(new).restore(0,1),(p,[[]],camera.rows,camera.icons))
        self.stage(new,'ok')
        self.publish(new)
        self.assertIsNone(cache(new).restore(0,1))

    def test_screen_refuses_foreign_key(self):
        job=self.claim()
        with self.assertRaises(ValueError):
            job.publish_screen(self.c,{'match_id':42,'status':'review only'},'123',1,'0-0','QUEUED')
        self.assertEqual(self.c.execute('SELECT count(*) FROM vod_screens').fetchone()[0],0)


class ContactTests(unittest.TestCase):
    def test_matching_track_required(self):
        from .overhead import link
        frames=[dict(team=[[8,25+i,45,1,.95]]) for i in range(6)]
        tr=dict(fps=6,slots=[dict(symbol=8)],frames=frames)
        reads=[[i,8,.85,120,50] for i in range(6)]
        self.assertEqual(len(link(tr,reads,[])),1)
        self.assertEqual(len(link(tr,reads,[3])),2)
        self.assertFalse(link(tr,reads[:1],[]))
        self.assertFalse(link(tr,[[i,9,.9,1,1] for i in range(5)],[]))
        self.assertFalse(link(tr,reads[:2],[1]))
        frames[1]['team'][0][3]=2
        self.assertFalse(link(tr,reads[:2],[]))
        frames[1]['team'][0][3]=1
        frames[1]['team'][0][4]=.52
        self.assertFalse(link(tr,reads[:2],[]))
        self.assertFalse(link(tr,[reads[0],reads[4]],[]))
        with self.assertRaises(ValueError):link(tr,[reads[0]]*2,[])

    def test_empty_pitch(self):
        from .overhead import marker
        img=np.full((540,960,3),[35,120,49],np.uint8)
        self.assertIsNone(marker(img,406,216,34))
        self.assertIsNone(marker(img,2,34,32))


class KitTests(unittest.TestCase):
    def test_swatches(self):
        board=np.full((120,256,3),255,np.uint8)
        board[70:86,95:190]=0
        board[51:70,188:190]=[200,30,10]
        for x in (92,95,97):
            self.assertEqual(stripes((board,x,70)),[[255]*3,[200,30,10]])
        board[51:70,188:190]=255
        self.assertIsNone(stripes((board,95,70)))
        self.assertIsNone(stripes(None))

    def test_consensus(self):
        colors=[[235]*3,[20]*3]
        rows=[(i*3,'H','A',colors) for i in range(5)]
        self.assertEqual(consensus(rows,['H','A'])['status'],'stable')
        self.assertEqual(consensus(rows,['A','H'])['status'],'unreadable')
        self.assertEqual(consensus(rows[:3],['H','A'])['status'],'inconsistent')
        rows.extend([(18+i*3,'H','A',colors[::-1]) for i in range(4)])
        self.assertEqual(consensus(rows,['H','A'])['status'],'inconsistent')

    def test_swapped_and_similar_shirts(self):
        s=dict(status='stable',bgr=[[235]*3,[20]*3])
        kit=SimpleNamespace(home_lab=[30,127,129],away_lab=[220,125,124])
        self.assertTrue(assignment(kit,s)['flip'])
        kit.away_lab=[31,128,121]
        self.assertEqual(assignment(kit,s)['status'],'unresolved')

    @unittest.skipUnless((LAB/'kit-checks.json').exists(),'public samples')
    def test_openings(self):
        checks=read('kit-checks.json')
        self.assertEqual([r['home_lighter'] for r in checks],[True,False,True,True])
        for r in checks:
            home,away=r['decision']['shirts']
            result=assignment(SimpleNamespace(home_lab=away,away_lab=home),r['swatches'])
            self.assertEqual(result['flip'],not r['decision']['flip'])

class DispatchTests(unittest.TestCase):
    def test_share_and_manual_priority(self):
        from .check_schedule import busy,simulate
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        busy(c)
        r=simulate(c,188)
        self.assertEqual(r['first'][0][0],97)
        self.assertEqual(r['distinct'],188)
        self.assertEqual(len(r['by_league']),10)
        self.assertTrue(.13<r['backfill_share']<.18)

    def test_service_charged_at_last_pulse(self):
        from .check_schedule import busy
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        busy(c)
        job=Lease(1,LAB)
        with c:
            c.execute('BEGIN IMMEDIATE')
            job.claim(c)
            c.execute("UPDATE vod_dispatch_usage SET started=datetime('now','-2 hours')")
            c.execute("UPDATE vod_job_leases SET expires_utc=datetime('now','-1 hour')")
            c.execute("UPDATE vod_processing_queue SET status='QUEUED' WHERE match_id=1")
        tier,seconds=c.execute('SELECT tier,seconds FROM vod_dispatch_usage').fetchone()
        self.assertEqual(tier,'recent')
        self.assertAlmostEqual(seconds,901,delta=1)


class ReplayTests(unittest.TestCase):
    @unittest.skipUnless((LAB/'marker-replay.json').exists(),'public replay')
    def test_links_disjoint_and_repeatable(self):
        from .overhead import link,camera_only
        import json
        report=read('marker-replay.json')
        screen=read('live-screen.json')
        root=LAB/screen['folder']
        raw=(root/'lineup.html').read_text(encoding='utf8')
        data=json.JSONDecoder().raw_decode(raw.split('const data=',1)[1])[0]
        saved=json.loads((root/'marker-links.json').read_text())
        self.assertEqual((data['match_id'],data['vod']),(1658021,'2954983023'))
        w=link(data['tracking'],saved['marks'],saved['cuts'])
        o=camera_only(saved['marks'],w,saved['cuts'],saved['fps'])
        self.assertEqual((w,o),(report['windows'],report['camera_only']))
        self.assertTrue(w and o)
        self.assertFalse({x[0] for s in w for x in s['reads']}&{x[0] for s in o for x in s['reads']})
        self.assertTrue(all('uid' not in s and 'segment' not in s for s in o))
        self.assertEqual(len({p['uid'] for p in data['players']}),22)

    def test_occlusion_and_conflict(self):
        from .overhead import anchor
        frames=[dict(team=[[8,25,45,1,.95]],ball=[25,45]) for i in range(9)]
        self.assertEqual(anchor(frames,4,8,6,set())[2],'visible')
        frames[4]['ball']=[50,45]
        self.assertIsNone(anchor(frames,4,8,6,set()))
        frames[4]['team']=[]
        self.assertIsNone(anchor(frames,4,8,6,set()))
        frames[4]['ball']=None
        self.assertEqual(anchor(frames,4,8,6,set())[2],'bracketed')
        self.assertIsNone(anchor(frames,4,8,6,{5}))
        frames[4]['ball']=[25,45]
        self.assertEqual(anchor(frames,4,8,6,{5})[2],'nearby')
        frames[5]['team'][0][3]=2
        self.assertIsNone(anchor(frames,4,8,6,set()))

