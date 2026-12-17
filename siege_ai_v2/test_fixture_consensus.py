import unittest
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path
from .state_consensus import recover
from .scout_evidence import validate_cues
from .fixture_queue import run


class Consensus(unittest.TestCase):
    def setUp(self):
        def frame():
            def team(y):return [[j,20+j*15,y,1,1] for j in range(11)]
            return dict(live=True,cut=False,team=team(30),other=team(65),
                        supports=dict(team={},other={}),ball=[32,21,1])
        self.fs=[frame() for _ in range(6)]
        self.g=deepcopy(self.fs)
        for f,g in zip(self.fs,self.g):
            f['team'][1][3]=7
            g['team'].reverse()

    def test_permutation_and_support(self):
        self.g[2]['team'][9][3]=6
        before=deepcopy(self.g)
        stats=recover(self.fs,self.g)
        self.assertEqual((stats['hits'],stats['recovered']),(5,6))
        self.assertEqual(self.fs[2]['supports']['team']['1'],[0,1,3,4,5])
        self.assertEqual(self.fs[2]['team'][1],[1,35.,30.,6,1])
        self.assertEqual(self.g,before)
        self.assertRaises(ValueError,recover,self.fs,self.g)

    def test_donor_cut(self):
        self.g[3]['cut']=True
        self.assertFalse(recover(self.fs,self.g))

    def test_ambiguous_neighbour(self):
        for g in self.g:g['team'][9][1]=21
        self.assertFalse(recover(self.fs,self.g))

    def test_incompatible_motion(self):
        for i,g in enumerate(self.g):g['team'][9][2]+=10*(i%2)
        self.assertFalse(recover(self.fs,self.g))

    def test_incomplete(self):
        self.assertRaises(ValueError,recover,self.fs,self.g[:-1])


class Cues(unittest.TestCase):
    def test_score_registration(self):
        d=dict(id=1,vod='v',start=3,frames=[None]*10,fps=6)
        match=dict(home_team='a',away_team='b',home_score=0,away_score=1)
        event=dict(timestamp_s=1,score='0-1',team='AWAY')
        raw=dict(mid=1,vod='v',start=3,frames=10,teams=['a','b'],expected=[0,1],
                 coverage=dict(clock_complete=True,last_score='0-1',score_changes=[event]))
        self.assertEqual(validate_cues(raw,d,match),[dict(i=6,display='0-1')])
        self.assertRaises(ValueError,validate_cues,dict(raw,start=2),d,match)
        self.assertRaises(ValueError,validate_cues,dict(raw,teams=['b','a']),d,match)
        event['timestamp_s']=2
        self.assertRaises(ValueError,validate_cues,raw,d,match)
        event.update(timestamp_s=1,team='HOME')
        self.assertRaises(ValueError,validate_cues,raw,d,match)

    @patch('siege_ai_v2.fixture_queue.time.sleep')
    @patch('siege_ai_v2.fixture_queue.is_fc27_running',side_effect=[True,True,False,False,False])
    @patch('siege_ai_v2.fixture_queue.finished',side_effect=[False,True,False,True])
    @patch('siege_ai_v2.fixture_queue.subprocess.call',side_effect=[75,0,0])
    def test_pause_resume(self,call,finished,guard,sleep):
        run(['mindset','villarreal'],Path('base'),Path('cache'),Path('target'))
        self.assertEqual([a.args[0][4] for a in call.call_args_list],['mindset','mindset','villarreal'])
        self.assertEqual(sleep.call_count,2)
