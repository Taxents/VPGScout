"""Queue comparison boundaries without external downloads."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
import sqlite3,json,zlib
from . import pair_worker as worker
from .hls_streamer import search_opening


class Opposing(TestCase):
    def setUp(self):
        c=self.db=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript("""
        CREATE TABLE fixtures(match_id,home_team,home_slug,away_team,away_slug,kickoff_utc,
           status,is_forfeit,home_score,away_score,league_slug);
        INSERT INTO fixtures VALUES(1,'Club A','a','Club B','b','2026-12-10T18:00:00Z','complete',0,1,0,'league');
        CREATE TABLE vod_catalogue(login,payload);
        """)
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.players=[dict(uid=i+1,side=i//11,name=f'player{i}') for i in range(22)]
        def lobby(side):
            times=[50+side*300,60+side*300]
            return dict(side=side,slots=[dict(uid=11*side+i+1,role=str(i),exact_reads=2,exact_times=times,
                                              handle_source='vpg') for i in range(11)],times=times)
        self.first=lobby(0)
        self.second=lobby(1)
        self.alt=dict(channel='other',vod_id='202',est_offset_s=280,vod_length_s=1800,hls_url='signed-alt')
        self.rows=[[3*i+(96 if i>=120 else 0),int(i*22.5),'XA','XB',[int(i>=160),0]] for i in range(241)]
        self.scan=[[400+4*i+(96 if i>=90 else 0),i*30,'XA','XB',[int(i>=120),0]] for i in range(181)]
        for target,ret in [('auto_queue.gather_linked_twitch_channels',['FIRST','other']),
                           ('auto_queue.find_matching_twitch_vod',self.alt),
                           ('windows.scan',(self.scan,len(self.scan))),('lobby.probe',self.second)]:
            p=patch('siege_ai_v2.'+target,return_value=ret)
            setattr(self,target.split('.')[-1],p.start())
            self.addCleanup(p.stop)
        ocr=patch('rapidocr_onnxruntime.RapidOCR')
        ocr.start()
        self.addCleanup(ocr.stop)
        self.progress=Mock()

    def compare(self):
        return worker.run(self.db,Mock(mid=1),dict(channel='first',vod_id='101',hls_url='signed-primary'),
                100,self.first,self.players,self.rows,[],6,self.folder,self.progress,Mock())

    def test_no_candidate_no_scan(self):
        self.find_matching_twitch_vod.return_value=None
        self.assertEqual(self.compare()['status'],'no opposing archive')
        self.assertEqual(self.find_matching_twitch_vod.call_args.args[1],['other'])
        self.assertEqual(self.find_matching_twitch_vod.call_args.kwargs['exclude_vods'],['101'])
        self.assertEqual(self.gather_linked_twitch_channels.call_args.kwargs['only_team'],'Club B')
        self.scan.assert_not_called()

    def test_weak_primary_no_network(self):
        self.first['slots'].pop()
        self.assertEqual(self.compare()['status'],'insufficient primary evidence')
        self.gather_linked_twitch_channels.assert_not_called()

    def test_cancel_before_network(self):
        self.progress.side_effect=InterruptedError()
        with self.assertRaises(InterruptedError):self.compare()
        self.gather_linked_twitch_channels.assert_not_called()

    def test_no_score_no_pair(self):
        for r in self.scan.return_value[0]:r[4]=[0,0]
        self.assertEqual(self.compare()['status'],'opposing clock or score mismatch')
        self.probe.assert_not_called()

    def test_unrelated_lobby(self):
        self.second['slots'][0]['uid']=1
        with self.assertRaises(ValueError):self.compare()
        self.assertFalse(list(self.folder.iterdir()))

    def test_render_only_after_registration(self):
        def compare(info,*args):
            starts=list(worker.intervals(info))
            self.assertEqual(len(starts),2)
            return dict(info,fps=6,windows=[dict(start=a,alternate=b,paired=80,mistimed=5,ball=[],matches=[[]]) for a,b in starts])
        with patch.object(worker,'compare',side_effect=compare):
            result=self.compare()
        raw=(self.folder/'pair-review.html').read_bytes()
        self.assertEqual(result['crc32'],zlib.crc32(raw))
        self.assertFalse(result['analysis_eligible'])
        self.assertNotIn(b'signed-',raw)
        self.assertNotIn(b'Noir Nexo',raw)
        self.assertIn(b'Club B',raw)

    def test_no_unlinked_kickoff(self):
        def read(t):return (int(t*7.5),'XA','XB')
        self.assertIsNone(search_opening(read,0,500,0,['Club A','Club B'],('A','B')))
        self.assertIsNone(search_opening(read,0,500,0,['Club A','Club B'],('A','B'),lambda _:False))
        result=search_opening(read,0,500,0,['Club A','Club B'],('A','B'),lambda _:True)
        self.assertEqual(result['direct'],0)

