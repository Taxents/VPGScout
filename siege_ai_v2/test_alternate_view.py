import json
import sqlite3
from unittest import TestCase
from unittest.mock import patch
from .alternate_view import discover
from . import auto_queue as q


class Alternate(TestCase):
    def setUp(self):
        c=self.db=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        q.ensure_auto_queue_schema(c)
        c.executescript("""
        CREATE TABLE fixtures(match_id,home_team,away_team,kickoff_utc,league_slug,home_score,away_score,status,is_forfeit);
        INSERT INTO fixtures VALUES(1,'A','B','2026-12-10T20:45:00Z','L',2,1,'complete',0);
        INSERT INTO vod_processing_queue(match_id,league_slug,home_team,away_team,home_slug,away_slug,kickoff_utc,score_str,twitch_channel,vod_id)
        VALUES(1,'L','A','B','a','b','2026-12-10T20:45:00Z','2-1','primary','101');
        CREATE TABLE player_matches(match_id,team_name,vpg_user_id);
        """)
        c.executemany('INSERT INTO player_matches VALUES(1,?,?)',[('A' if i<=11 else 'B',i) for i in range(1,23)])
        evidence=dict(mid=1,vod='101',window=dict(start=10,end=902,tags=['AAA','BBB'],score='2-1',missing=[]),
            revision=dict(league_slug='L',kickoff_utc='2026-12-10T20:45:00Z',home_team='A',away_team='B',home_score=2,away_score=1))
        c.execute("INSERT INTO match_windows VALUES(1,'101',10,902,'AAA','BBB','2-1',?)",(json.dumps(evidence),))
        c.commit()

    def test_isolated_unverified_candidate(self):
        alt=dict(channel='second',vod_id='202',est_offset_s=30,vod_length_s=1200,hls_url='signed')
        with patch.object(q,'gather_linked_twitch_channels',return_value=['primary','second']) as gather,patch.object(
                q,'find_matching_twitch_vod',return_value=alt) as find:
            r=discover(self.db,1,1)
            self.assertEqual(gather.call_args.kwargs['only_team'],'A')
            self.assertEqual(find.call_args.args[1],['second'])
            self.assertEqual(find.call_args.kwargs['exclude_vods'],['101'])
            self.assertNotIn('signed',json.dumps(r))
            self.assertFalse(r['verified'])
            self.assertEqual(self.db.execute("SELECT vod_id FROM vod_processing_queue").fetchone()[0],'101')

    def test_roster_or_revision_change_rejected(self):
        with patch.object(q,'gather_linked_twitch_channels') as gather:
            self.db.execute('UPDATE fixtures SET home_score=1')
            with self.assertRaisesRegex(ValueError,'verified primary'):discover(self.db,1,1)
            self.db.execute('UPDATE fixtures SET home_score=2')
            self.db.execute('UPDATE player_matches SET vpg_user_id=2 WHERE vpg_user_id=1')
            with self.assertRaisesRegex(ValueError,'lineup'):discover(self.db,1,1)
            gather.assert_not_called()

