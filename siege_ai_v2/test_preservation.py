from contextlib import closing
from datetime import datetime,timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import TestCase,skipUnless

from .baseline import DB,LAB,read
from .inventory import inventory,lineup,evidence_state
from .preservation import backup,restore,migrate,signature
from .rollout_saved import apply
from .fixtures import pending_lineups
from .lineups import FIELDS,hydrate


class SavedData(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=self.root/'user.sqlite'
        self.c=c=sqlite3.connect(self.db)
        self.addCleanup(c.close)
        c.executescript("""
        CREATE TABLE shortlists(username,notes);
        INSERT INTO shortlists VALUES('Alex','keep my note');
        CREATE TABLE squad_plans(plan_key,plan_json);
        INSERT INTO squad_plans VALUES('p','{"starters":{"LW":"Alex"},"backups":{"LW":["Sam","Missing"]}}');
        CREATE TABLE club_contracts(team_slug,username);
        INSERT INTO club_contracts VALUES('b','Alex');
        CREATE TABLE player_matches(username,vpg_user_id,team_slug,match_date);
        INSERT INTO player_matches VALUES ('Alex',23,'a','2026-01-02'),('Sam',11,'b','2026-03-01'),('sam',12,'c','2026-04-04');
        CREATE TABLE player_meta(username,vpg_user_id,active_club_slug,hydrated_utc);
        """)

    def test_roster_conflict_preserves_saved_decisions(self):
        from .contract_links import attach
        expected=signature(self.c)
        row=dict(username='Alex',team_id=5,user_id=23,status='active')
        source=dict(utc='2026-12-01T12:00:00+00:00',clubs={'b':[row]})
        self.assertEqual(attach(self.c,source,expected)['states']['contract/linked'],1)
        row['team_id']=6
        row['user_id']=99
        with self.assertRaises(ValueError):attach(self.c,source,expected)
        self.assertFalse(self.c.execute('select 1 from studio_aliases where vpg_user_id=99').fetchone())
        row['team_id']=5
        self.assertEqual(attach(self.c,source,expected)['states']['contract/conflicting_alias'],1)
        self.assertEqual(self.c.execute("select vpg_user_id from studio_references where kind='contract'").fetchone()[0],23)
        self.assertEqual(signature(self.c),expected)

    def test_exact_restore_no_overwrite(self):
        folder=backup(self.db,self.root)
        out=self.root/'restored.sqlite'
        manifest=restore(folder,out)
        self.assertEqual(manifest['tables'],signature(self.c))
        with self.assertRaises(FileExistsError):restore(folder,self.db)
        with (folder/'studio.sqlite').open('ab') as f:f.write(b'damage')
        with self.assertRaises(ValueError):restore(folder,self.root/'bad.sqlite')

    def test_rename_transfer_and_handle_reuse(self):
        before=signature(self.c)
        self.assertEqual(migrate(self.c),{'shortlist/linked':1,'squad/linked':1,
            'squad/ambiguous':1,'squad/missing':1,'contract/club_unconfirmed':1})
        with self.c:
            self.c.execute("INSERT INTO player_matches VALUES('newname',23,'b','2026-02-01')")
        self.assertEqual(migrate(self.c)['contract/linked'],1)
        with self.c:
            self.c.execute("INSERT INTO player_matches VALUES('Alex',77,'a','2026-03-01')")
        self.assertEqual(migrate(self.c)['shortlist/conflicting_alias'],1)
        self.assertEqual(self.c.execute("SELECT vpg_user_id FROM studio_references WHERE kind='shortlist'").fetchone()[0],23)
        self.assertEqual(signature(self.c),before)

    def test_concurrent_change_and_malformed_plan(self):
        before=signature(self.c)
        with self.c:self.c.execute("UPDATE shortlists SET notes='edited during preview'")
        with self.assertRaises(ValueError):migrate(self.c,before)
        with self.c:self.c.execute("UPDATE squad_plans SET plan_json='incomplete'")
        with self.assertRaises(ValueError):migrate(self.c)
        self.assertEqual(self.c.execute("SELECT count(*) FROM sqlite_master WHERE name='studio_references'").fetchone()[0],0)

    def test_legacy_and_invalid(self):
        self.assertEqual(evidence_state(None),'legacy')
        self.assertEqual(evidence_state('{broken'),'invalid')
        self.assertEqual(evidence_state('{"verified":true,"checks":{"teams":true}}'),'review')
        self.assertEqual(lineup(dict(n=22,ids=21,h=11,a=11)),'invalid_or_duplicate_id')


@skipUnless(DB.exists() and (LAB/'r0-sources/1653934.json').exists(),'local development fixture required')
class LiveCopy(TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:')
        self.c.row_factory=sqlite3.Row
        self.addCleanup(self.c.close)
        with closing(read()) as src:src.backup(self.c)
        self.obj=json.loads((LAB/'r0-sources/1653934.json').read_text(encoding='utf8'))
        with self.c:
            self.c.execute("DELETE FROM player_matches WHERE match_id=1653934")
            self.c.execute("DELETE FROM lineup_health WHERE match_id=1653934")
            self.c.execute("UPDATE fixtures SET data_synced=0 WHERE match_id=1653934")
            self.c.execute("UPDATE vod_processing_queue SET status='QUEUED' WHERE status='PROCESSING'")

    def test_placeholder_requires_all_22_and_preserves_original(self):
        def fetch(path):
            return self.obj['players'] if path.endswith('/data/') else self.obj['meta']
        self.assertTrue(hydrate(self.c,1653934,fetch))
        mid=1653934
        with self.c:
            self.c.execute("DELETE FROM lineup_placeholders WHERE match_id=?",(mid,)) if self.c.execute(
                "select 1 from sqlite_master where name='lineup_placeholders'").fetchone() else None
            self.c.execute("DELETE FROM player_matches WHERE match_id=?",(mid,))
            for p in self.obj['players']:
                self.c.execute("""INSERT INTO player_matches(match_id,team_name,username,position)
                               VALUES(?,?,?,'CB')""",(mid,p['team_name'],p['username']))
        p=self.obj['players'][0]
        original=p['username']
        p['username']='wrong-player'
        self.assertFalse(hydrate(self.c,mid,fetch))
        p['username']=original
        with self.c:self.c.execute('UPDATE player_matches SET goals=1 WHERE match_id=? AND username=?',(mid,original))
        self.assertFalse(hydrate(self.c,mid,fetch))
        self.assertEqual(self.c.execute('SELECT sum(vpg_user_id) FROM player_matches WHERE match_id=?',(mid,)).fetchone()[0],0)
        with self.c:self.c.execute('UPDATE player_matches SET goals=0 WHERE match_id=?',(mid,))
        self.assertTrue(hydrate(self.c,mid,fetch))
        self.assertTrue(hydrate(self.c,mid,fetch))
        archive=self.c.execute('SELECT original_json FROM lineup_placeholders WHERE match_id=?',(mid,)).fetchall()
        self.assertEqual(len(archive),22)
        self.assertTrue(all(json.loads(r[0])['position']=='CB' for r in archive))

    def test_partial_identity_conflict(self):
        def fetch(path):
            return self.obj['players'] if path.endswith('/data/') else self.obj['meta']
        all_rows=self.obj['players']
        self.obj['players']=all_rows[:1]
        self.assertFalse(hydrate(self.c,1653934,fetch))
        self.obj['players']=all_rows
        with self.c:self.c.execute('UPDATE player_matches SET vpg_user_id=987654321 WHERE match_id=1653934')
        self.assertFalse(hydrate(self.c,1653934,fetch))
        self.assertEqual(self.c.execute("SELECT state FROM lineup_health WHERE match_id=1653934").fetchone()[0],'identity_conflict')
        self.assertEqual(self.c.execute('SELECT vpg_user_id FROM player_matches WHERE match_id=1653934').fetchone()[0],987654321)

    def test_fixture_invariant_and_transaction(self):
        c=self.c
        manifest=dict(tables=signature(c))
        obs=[(1653934,self.obj)]
        with self.assertRaises(ValueError):apply(c,obs,manifest,expected={})
        self.assertFalse(c.execute('SELECT 1 FROM player_matches WHERE match_id=1653934').fetchone())
        initial=apply(c,obs,manifest)
        self.assertEqual(initial['changes'][1653934],('complete','stored'))
        self.assertFalse(apply(c,obs,manifest)['changes'])
        self.assertEqual(manifest['tables'],signature(c))
        self.assertEqual(inventory(c)['fixtures'][1653934]['lineup'],'strict')

    def test_round_robin_and_queue_discrepancy(self):
        c=self.c
        with c:c.execute('DELETE FROM lineup_checks')
        due=pending_lineups(c,datetime.now(timezone.utc),20)
        counts={}
        for mid, in due:
            league=c.execute('SELECT league_slug FROM fixtures WHERE match_id=?',(mid,)).fetchone()[0]
            counts[league]=counts.get(league,0)+1
        self.assertEqual(len(counts),10)
        self.assertEqual(set(counts.values()),{2})
        c.execute("UPDATE vod_processing_queue SET score_str='wrong' WHERE match_id=1653934")
        self.assertIn(1653934,inventory(c)['issues']['revision_mismatch'])


class Publication(TestCase):
    def setUp(self):
        from .baseline import APP
        self.c=c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript("""
        CREATE TABLE fixtures(match_id,home_team,away_team,home_score,away_score,status,is_forfeit,league_slug);
        CREATE TABLE vod_runs_meta(run_id,match_id,home_team,away_team,score_str,league_slug,coverage_json,vod_url);
        CREATE TABLE vod_player_stats(run_id,team,review_json);
        CREATE TABLE vod_processing_queue(match_id,run_id,status,vod_url);
        CREATE TABLE player_matches(match_id,vpg_user_id,team_name);
        CREATE TABLE vod_club_motifs(run_id,club_name,kpis_json);
        INSERT INTO fixtures VALUES(1,'A','B',1,0,'complete',0,'L');
        INSERT INTO vod_processing_queue VALUES(1,'run','DONE','video');
        INSERT INTO player_matches VALUES(1,99,'A');
        INSERT INTO vod_player_stats VALUES('run','HOME','{"vpg_user_id":99,"identity_supported":true}');
        INSERT INTO vod_club_motifs VALUES('run','A','{"verified":true}');
        """)
        cov=dict(verified=True,checks={k:True for k in ('clock','teams','score','players','ball','control')})
        c.execute("INSERT INTO vod_runs_meta VALUES('run',1,'A','B','1-0','L',?,'video')",(json.dumps(cov),))
        c.executescript((APP/'src/published.sql').read_text(encoding='utf-8-sig'))

    def counts(self):
        return tuple(self.c.execute('select count(*) from approved_'+t).fetchone()[0]
                     for t in ('player_stats','club_motifs'))

    def test_revision_and_metadata_required(self):
        self.assertEqual(self.counts(),(1,1))
        for change in ("update vod_processing_queue set status='REVIEW'",
                       "update vod_processing_queue set run_id='new'",
                       "update fixtures set home_score=2",
                       "update vod_runs_meta set coverage_json='bad'",
                       "update vod_runs_meta set coverage_json=null",
                       "update vod_runs_meta set coverage_json=json_set(coverage_json,'$.checks.clock',0)"):
            self.c.execute('SAVEPOINT test')
            self.c.execute(change)
            self.assertEqual(self.counts(),(0,0))
            self.c.execute('ROLLBACK TO test')
            self.c.execute('RELEASE test')

    def test_wrong_team_duplicate_and_missing_uid(self):
        self.c.execute("update vod_player_stats set team='AWAY'")
        self.assertEqual(self.counts(),(0,1))
        self.c.execute("update vod_player_stats set team='HOME'")
        self.c.execute("insert into player_matches values (1,99,'B')")
        self.assertEqual(self.counts(),(0,1))
        self.c.execute("delete from player_matches where team_name='B'")
        self.c.execute("update vod_player_stats set review_json='{}'")
        self.assertEqual(self.counts(),(0,1))

