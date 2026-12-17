from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from . import auto_queue as q
from .backfill import run, capture, candidates
from .baseline import LAB, read
from .fixtures import needs_lineup, pending_lineups
from .lineups import FIXTURE_SQL, hydrate, normalize_team_spacing, stage


class Discovery(TestCase):
    def setUp(self):
        self.c=c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        q.ensure_auto_queue_schema(c)
        c.executescript("""
            CREATE TABLE player_matches(match_id,username,vpg_user_id,team_name);
            INSERT INTO player_matches VALUES(10,'Old',42,'A'),(10,'New',51,'B'),(10,'Uncertain',0,'B');
            CREATE TABLE player_meta(username,vpg_user_id,twitch_login,hydrated_utc);
            INSERT INTO player_meta VALUES('Old',84,'wronguser',''),('New',51,'','');
            INSERT INTO twitch_channels(entity_type,entity_key,twitch_login,club_name) VALUES('PLAYER','old','wronguser','A');
        """)
        mock=patch.object(q.time,'sleep')
        mock.start()
        self.addCleanup(mock.stop)

    def discover(self):
        return q.gather_linked_twitch_channels(self.c,10,'A','','B','')

    def test_guard_does_not_assume_limited_visibility_is_idle(self):
        import psutil
        from types import SimpleNamespace
        from . import hls_streamer as hls
        system=SimpleNamespace(pid=4,info={'name':'System'})
        game=SimpleNamespace(pid=1234,info={'name':'FC27.EXE'})
        with patch.object(hls.os,'name','nt'),patch.object(psutil,'process_iter') as processes,patch.object(
                hls.subprocess,'check_output',side_effect=OSError('unavailable')):
            processes.return_value=[system]
            self.assertFalse(hls.is_fc27_running())
            processes.return_value=[system,game]
            self.assertTrue(hls.is_fc27_running())
            processes.return_value=[]
            self.assertTrue(hls.is_fc27_running())

    def test_account_reuse_and_empty_contract_profile(self):
        def get(path,**kw):
            self.assertFalse(self.c.in_transaction)
            return {'users/Old/':dict(id=84,twitch='wronguser'),
                    'users/New/':dict(id=51,twitch='https://www.twitch.tv/Correct') }[path]
        with patch.object(q,'vpg_get',side_effect=get) as fetch:
            self.assertEqual(self.discover(),['correct'])
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(self.discover(),['correct'])
            self.assertEqual(fetch.call_count,3)
        self.assertEqual(self.c.execute('select vpg_user_id from player_stream_checks').fetchall(),[(51,)])
        self.assertIsNone(q.parse_twitch_login('https://nottwitch.tv/wronguser'))

    def test_renamed_account_and_negative_cache(self):
        self.c.execute("INSERT INTO player_meta VALUES('Renamed',42,'founduser',?)",(q._iso(q._now_utc()),))
        self.c.commit()
        with patch.object(q,'vpg_get',return_value=dict(id=51,twitch=None)) as fetch:
            self.assertEqual(self.discover(),['founduser'])
            self.assertEqual(self.discover(),['founduser'])
            self.assertEqual(fetch.call_count,1)
            self.c.execute("UPDATE player_stream_checks SET fetched='2000-01-01'")
            self.assertEqual(self.discover(),['founduser'])
            self.assertEqual(fetch.call_count,2)

    def test_balanced_lookup_budget(self):
        self.c.executemany("INSERT INTO player_matches VALUES(10,?,?,?)",
                           [(str(i),i,'A' if i<=10 else 'B') for i in range(1,21)])
        with patch.object(q,'vpg_get',return_value=None) as get:
            self.discover()
            self.assertEqual([x.args[0] for x in get.call_args_list],
                             ['users/1/','users/11/','users/2/','users/12/'])

    def test_three_channels_do_not_hide_missing_side(self):
        for i in range(3):
            self.c.execute("INSERT INTO twitch_channels(entity_type,entity_key,twitch_login,club_name) VALUES('CLUB','a',?,'A')",(f'known{i}',))
        with patch.object(q,'vpg_get',return_value=dict(id=51,twitch='newstream')) as get:
            self.assertIn('newstream',self.discover())
            self.assertEqual([x.args[0] for x in get.call_args_list],['users/New/'])
            get.reset_mock()
            self.discover()
            get.assert_not_called()
            q.gather_linked_twitch_channels(self.c,10,'A','','B','',attempt=1)
            self.assertEqual([x.args[0] for x in get.call_args_list],['users/Old/'])

    def test_target_side_and_primary_archive_exclusion(self):
        with patch.object(q,'vpg_get',return_value=dict(id=51,twitch='newstream')) as get:
            channels=q.gather_linked_twitch_channels(self.c,10,'A','','B','',only_team='B')
            self.assertEqual(channels,['newstream'])
            self.assertEqual([x.args[0] for x in get.call_args_list],['users/New/'])
        stamp='2026-12-10T20:45:00Z'
        rows=[dict(id='100',createdAt=stamp,lengthSeconds=3600)]
        with patch.object(q,'twitch_user_vods',return_value=rows),patch.object(q,'resolve_twitch_hls_url') as play:
            self.assertIsNone(q.find_matching_twitch_vod(self.c,channels,stamp,{'100'},exclude_vods=[100]))
            play.assert_not_called()
        with self.assertRaises(ValueError):
            q.gather_linked_twitch_channels(self.c,10,'A','','B','',only_team='Not present')

    def test_retry_rotates_past_invalid_users(self):
        self.c.executemany("INSERT INTO player_matches VALUES(10,?,?,?)",
                           [(str(i),i,'A' if i<=10 else 'B') for i in range(1,21)])
        with patch.object(q,'vpg_get',return_value=None) as get:
            q.gather_linked_twitch_channels(self.c,10,'A','','B','',attempt=1)
            self.assertEqual([x.args[0] for x in get.call_args_list],
                             ['users/3/','users/13/','users/4/','users/14/'])

    def test_provider_cooldown_shared(self):
        err=HTTPError('public',429,'wait',{'Retry-After':'600'},None)
        with patch.object(q.urllib.request,'urlopen',side_effect=err) as get:
            self.assertIsNone(q.vpg_get('matches/1/',conn=self.c))
            self.assertIsNone(q.vpg_get('users/second/',conn=self.c))
            self.assertEqual(get.call_count,1)
            self.assertGreater(self.c.execute('select retry_after from vpg_cooldown').fetchone()[0],q.time.time()+590)


    def test_playable_is_not_a_hit_and_deferred_source_is_last(self):
        stamp='2026-12-10T20:45:00Z'
        self.c.execute("INSERT INTO twitch_channels(entity_type,entity_key,twitch_login) VALUES('CLUB','test','first')")
        self.c.commit()
        def catalogue(login,first):
            return [dict(id='100' if login=='first' else '200',createdAt=stamp,lengthSeconds=3600)]
        with patch.object(q,'twitch_user_vods',side_effect=catalogue) as fetch, patch.object(
                q,'resolve_twitch_hls_url',return_value=('temporary',720)) as play:
            result=q.find_matching_twitch_vod(self.c,['first','second'],stamp,{'100'})
            self.assertEqual(result['vod_id'],'200')
            self.assertEqual(play.call_count,1)
            self.assertEqual(q.find_matching_twitch_vod(self.c,['first'],stamp,{'100'})['vod_id'],'100')
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(self.c.execute("select vod_hits from twitch_channels where twitch_login='first'").fetchone()[0],0)

    def test_outage_and_single_restricted_archive(self):
        stamp='2026-12-10T20:45:00Z'
        with patch.object(q,'twitch_user_vods',side_effect=RuntimeError('TWITCH_CATALOGUE_UNAVAILABLE')):
            with self.assertRaises(RuntimeError):q.find_matching_twitch_vod(self.c,['a'],stamp)
        self.assertFalse(self.c.execute("select 1 from vod_catalogue").fetchone())
        videos=[dict(id=str(n),createdAt=stamp,lengthSeconds=1000) for n in (100,200)]
        with patch.object(q,'twitch_user_vods',return_value=videos), patch.object(
                q,'resolve_twitch_hls_url',side_effect=[q.SubOnlyVodError('restricted'),('ok',720),('ok',720)]) as play:
            for _ in range(2):
                self.assertEqual(q.find_matching_twitch_vod(self.c,['a'],stamp)['vod_id'],'200')
            self.assertEqual(play.call_count,3)

    def test_source_history_fenced_and_scoped(self):
        from .queue_lease import Lease,LostLease
        from . import source_history
        c=self.c
        c.execute("""INSERT INTO vod_processing_queue(match_id,home_team,away_team,kickoff_utc,
            score_str,twitch_channel,vod_id,seek_offset_s)
            VALUES(10,'A','B','2026-12-10','1-0','first','100',63)""")
        c.execute("INSERT INTO twitch_channels(entity_type,entity_key,twitch_login) VALUES('CLUB','test','first')")
        job=Lease(10,LAB)
        job.claim(c)
        c.commit()
        cov=dict(checks=dict(clock=True,teams=True,score=True,control=False),last_score='0-1')
        def record():
            with c:
                c.execute('BEGIN IMMEDIATE')
                source_history.record(c,job,cov,'auto_10_test')
        record()
        self.assertEqual(source_history.recent_failures(c,10),{'100'})
        with c:c.execute("UPDATE vod_processing_queue SET score_str='2-0'")
        self.assertFalse(source_history.recent_failures(c,10))
        cov['last_score']='2-0'
        record()
        record()
        self.assertEqual(c.execute("select vod_hits from twitch_channels where twitch_login='first'").fetchone()[0],1)
        with c:c.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER'")
        with self.assertRaises(LostLease):record()


class Backfill(TestCase):
    def setUp(self):
        self.c=c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        with closing(read()) as src:src.backup(c)
        self.mid=1653934
        self.f=c.execute(FIXTURE_SQL,(self.mid,)).fetchone()
        self.source=json.loads((LAB/'r0-sources/1653934.json').read_text(encoding='utf8'))
        with c:
            c.execute('DELETE FROM lineup_checks')
            c.execute('DELETE FROM lineup_health')
            c.execute('UPDATE fixtures SET data_synced=0 WHERE match_id=?',(self.mid,))

    def test_distinct_retry_windows_and_order(self):
        at=datetime.now(timezone.utc)
        for state,wait in [('unavailable',15),('empty',1440),('partial',1440)]:
            with self.c:
                self.c.execute('INSERT OR REPLACE INTO lineup_checks VALUES(?,?)',(self.mid,at.isoformat()))
                self.c.execute("INSERT OR REPLACE INTO lineup_health VALUES(?,?,0,0,?,'')",
                               (self.mid,state,at.isoformat()))
            self.assertFalse(needs_lineup(self.c,self.mid,at+timedelta(minutes=wait-1)))
            self.assertTrue(needs_lineup(self.c,self.mid,at+timedelta(minutes=wait+1)))
            if state=='unavailable':
                self.assertIn((self.mid,),pending_lineups(self.c,at+timedelta(minutes=16)))
        with self.c:
            self.c.execute('UPDATE fixtures SET kickoff_utc=? WHERE match_id=?',(at.isoformat(),self.mid))
        self.assertFalse(needs_lineup(self.c,self.mid,at+timedelta(minutes=59)))
        self.assertTrue(needs_lineup(self.c,self.mid,at+timedelta(minutes=61)))

    def test_newer_result_survives_old_scan_and_pagination(self):
        now=datetime.now(timezone.utc)
        get=lambda p:self.source['meta'] if not p.endswith('data/') else {'count':22,'results':self.source['players'][:11]}
        with self.assertRaises(ValueError):capture(self.mid,self.f,get)
        self.assertFalse(hydrate(self.c,self.mid,get,at=now))
        self.assertFalse(hydrate(self.c,self.mid,lambda p:[],at=now-timedelta(hours=1)))
        self.assertEqual(self.c.execute('select checked_utc,state from lineup_health').fetchone(),
                         (now.isoformat(),'unavailable'))

    def test_resume_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            first=candidates(self.c,root,1)[0]
            def get(path):
                if path.endswith('data/'):return []
                mid,fx=first
                return dict(id=mid,status='complete',home_score=fx[7],away_score=fx[8],unrelated='secret')
            self.assertEqual(run([first],root,get),{'empty':1})
            self.assertNotIn(first,candidates(self.c,root,2))
            self.assertNotIn('secret',next(root.glob('ready/*.json')).read_text())
            def unavailable(path):raise RuntimeError('slow down')
            self.assertEqual(run([first]*5,root,unavailable),{'RuntimeError':1})

    def test_binding_fresh_queue_and_revision_drift(self):
        from .bind_window import bind
        from .scheduling import CURRENT_WINDOW
        c=self.c
        c.row_factory=sqlite3.Row
        source=json.loads((LAB/'archive-2954983023-4950.json').read_text(encoding='utf8'))
        mid=source['mid']
        with c:c.execute("UPDATE vod_processing_queue SET vod_id='',twitch_channel='',status='QUEUED' WHERE match_id=?",(mid,))
        bind(c,dict(source,channel='testchannel'),('ATL','SG'),True)
        query=f"""SELECT q.vod_id,q.twitch_channel FROM match_windows w JOIN vod_processing_queue q
            USING(match_id) WHERE w.match_id=? AND {CURRENT_WINDOW}"""
        self.assertEqual(tuple(c.execute(query,(mid,)).fetchone()),(source['vod'],'testchannel'))
        with c:c.execute("UPDATE vod_processing_queue SET away_team='Other' WHERE match_id=?",(mid,))
        self.assertIsNone(c.execute(query,(mid,)).fetchone())
        with self.assertRaises(ValueError):bind(c,source,('ATL','SG'),True)

    def test_delayed_game_and_insufficient_evidence(self):
        from .check_delayed import check
        from .hls_streamer import search_opening
        observations=check()
        self.assertEqual(len(observations['variants']),18)
        self.assertIn('score',observations['windows'][0]['missing'])
        self.assertIn('clock',observations['windows'][1]['missing'])
        for read in (lambda t:(100,'WEN','SG'),lambda t:(t*6,'NOI','SG')):
            self.assertIsNone(search_opening(read,0,500,0,('WENELIZE UNITED','Siege'),('WNL','SGE')))

    def test_spacing_requires_both_elevens_uid_and_slug(self):
        _,rows=stage(self.mid,self.f,self.source['meta'],self.source['players'])
        uid=rows[0][2]
        with self.c:
            self.c.execute("UPDATE player_matches SET team_name=team_name||' ',team_slug='wrong' WHERE match_id=? AND vpg_user_id=?",(self.mid,uid))
            self.assertFalse(normalize_team_spacing(self.c,self.mid,rows,'now'))
            self.c.execute("UPDATE player_matches SET team_slug=? WHERE match_id=? AND vpg_user_id=?",(rows[0][7],self.mid,uid))
            self.assertFalse(normalize_team_spacing(self.c,self.mid,rows[:-1],'now'))
            self.assertTrue(normalize_team_spacing(self.c,self.mid,rows,'now'))
            self.assertFalse(normalize_team_spacing(self.c,self.mid,rows,'now'))

