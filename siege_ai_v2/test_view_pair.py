from unittest import TestCase
from unittest.mock import Mock,patch
import numpy as np
from .lobby import positions,read_lobby
from .view_pair import verify,paired_time,period_offsets
from .pair_registration import registration,associate,ball_runs


class ObscuredBadge(TestCase):
    def test_require_visible_keeper_caption(self):
        image=np.zeros((720,1280,3),np.uint8)
        for x,y in [(581,181),(708,181),(373,334),(515,334),(644,334),(774,334),
                    (917,334),(644,490),(438,513),(851,513)]:
            image[y-4:y+4,x-8:x+8]=[230,130,0]
        self.assertFalse(positions(image))
        image[601:604,637:653]=[230,130,0]
        self.assertIn((645,608),positions(image))
        def scan(word):
            ocr=Mock()
            roles='LS RS LM LCM CDM RCM RM CB LCB RCB X'.split()
            ocr.text_recognizer.side_effect=[([(k,.9) for k in roles],None),([(word,.9)],None),
                                             ([('name',.9)]*11,None)]
            return read_lobby(image,ocr)
        self.assertFalse(scan('Bench'))
        row=scan('Goalkeeper')
        self.assertEqual(len(row),11)
        self.assertEqual([p['role'] for p in row][:2],['LST','RST'])


class ClockPair(TestCase):
    def setUp(self):
        self.fixture=dict(match_id=1,status='complete',is_forfeit=0,home_team='Club A',away_team='Club B',
                          home_score=0,away_score=1,league_slug='test',kickoff_utc='2026-12-10T18:00:00Z')
        self.roster=[dict(uid=i+1,side=i//11) for i in range(22)]
        self.views=[]
        for side in range(2):
            start=100+side*300
            anchors=[[start+4*i+(100 if i>=90 else 0),30*i,'XX','YY',[0,int(i>=140)]] for i in range(181)]
            times=[start-50,start-54]
            slots=[dict(role=str(i),uid=side*11+i+1,exact_times=times,exact_reads=2,handle_source='vpg') for i in range(11)]
            src=dict(mid=1,vod=str(100+side),anchors=anchors,step=4)
            self.views.append((src,dict(mid=1,vod=src['vod'],start=start-10,lobby=dict(side=side,slots=slots,times=times))))

    def check(self):return verify(self.fixture,self.roster,self.views)

    def test_two_halves_and_break(self):
        r=self.check()
        self.assertFalse(r['analysis_eligible'])
        self.assertEqual(paired_time(r['periods'],120),420)
        self.assertEqual(paired_time(r['periods'],620),920)
        self.assertIsNone(paired_time(r['periods'],500))
        self.assertIsNone(paired_time(r['periods'],20))

    def test_reject_duplicate_archive(self):
        for v in self.views[1]:v['vod']='100'
        with self.assertRaises(ValueError):self.check()

    def test_reject_wrong_side(self):
        self.views[0][1]['lobby']['slots'][0]['uid']=12
        with self.assertRaises(ValueError):self.check()

    def test_reject_different_goal_time(self):
        for a in self.views[1][0]['anchors'][115:140]:a[4]=[0,1]
        with self.assertRaises(ValueError):self.check()

    def test_reject_mid_period_stream_loss(self):
        for a in self.views[0][0]['anchors'][45:]:a[0]+=10
        with self.assertRaises(ValueError):self.check()

    def test_static_overlay_is_not_a_clock(self):
        row=[[[100,50,45]],[],[]]
        with self.assertRaises(ValueError):registration([row]*80,[row]*80)

    def test_ambiguous_neighbours(self):
        self.assertFalse(associate(np.array([[51,55]]),np.array([[50,55],[52,55]]),[0,0]))

    def test_no_single_frame_or_jump(self):
        rows=[[[],[],[[85,x,48]]] for x in (10,12,50,51,52)]
        runs=ball_runs(rows,rows,[0,0])
        self.assertEqual([r[0] for r in runs[0]],[2,3,4])

