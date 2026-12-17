from unittest import TestCase
import json
import sqlite3

from .broadcast_candidate import support


class BroadcastCandidate(TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        self.conn.executescript("""
            CREATE TABLE fixtures(match_id,home_team,away_team,home_score,away_score,kickoff_utc,status,is_forfeit);
            CREATE TABLE vod_processing_queue(match_id,vod_id,twitch_channel,seek_offset_s,kickoff_utc,vod_url,score_str);
            CREATE TABLE vod_catalogue(login,payload);
            INSERT INTO fixtures VALUES(1,'Wolfreal Sportec','Pirate Esport',1,2,'2026-12-10T22:15:00Z','complete',0);
            INSERT INTO vod_processing_queue VALUES(1,'123','wolfrealsportec',42,'2026-12-10T22:15:00Z',
                'https://www.twitch.tv/videos/123','1-2');
        """)
        self.vod=dict(id='123',createdAt='2026-12-10T22:12:18Z',lengthSeconds=1095,title='VPG EU Vs Pirate Esport')
        self.conn.execute('INSERT INTO vod_catalogue VALUES(?,?)',('wolfrealsportec',json.dumps([self.vod])))
        self.cov=dict(clock_complete=True,clock_reset=False,clock_bins=9,verified=False,scoreboard=['WLF','PRT'],
                      scoreboard_votes=250,clock_samples=252,last_score='1-2',kit_swatches=dict(status='stable'))

    def check(self,**changes):
        return support(self.conn,1,['Wolfreal Sportec','Pirate Esport'],'https://www.twitch.tv/videos/123',
                       42,'1-2',dict(self.cov,**changes))

    def test_scoped_support_only(self):
        proof=self.check()
        self.assertFalse(proof['publication'])
        self.assertEqual(proof['kickoff_delta_s'],120)
        self.assertFalse(self.cov['verified'])
        for bad in (dict(clock_complete=False),dict(clock_reset=True),dict(last_score='2-1'),
                    dict(scoreboard=['PRT','WLF']),dict(scoreboard_votes=220),dict(verified=True),
                    dict(kit_swatches={'status':'inconsistent'})):
            self.assertIsNone(self.check(**bad))

    def test_conflicting_title_ownership_and_time(self):
        for changes in (dict(title='VPG Vs Pirate Esport Academy'),dict(title='Pirate Esport'),
                        dict(createdAt='2026-12-10T21:15:00Z'),dict(lengthSeconds=410),dict(id='124')):
            self.conn.execute('UPDATE vod_catalogue SET payload=?',(json.dumps([dict(self.vod,**changes)]),))
            self.assertIsNone(self.check())
        self.conn.execute('UPDATE vod_catalogue SET payload=?',(json.dumps([self.vod,self.vod]),))
        self.assertIsNone(self.check())

    def test_repeated_fixture_and_stale_score(self):
        self.conn.execute('INSERT INTO fixtures SELECT 2,home_team,away_team,home_score,away_score,kickoff_utc,status,is_forfeit FROM fixtures')
        self.assertIsNone(self.check())
        self.conn.execute('DELETE FROM fixtures WHERE match_id=2')
        self.conn.execute('UPDATE fixtures SET home_score=3')
        self.assertIsNone(self.check())

