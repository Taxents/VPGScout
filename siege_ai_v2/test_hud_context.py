import unittest
from copy import deepcopy
from .hud_context import annotate


class HudContext(unittest.TestCase):
    def setUp(self):
        self.data=dict(track_key='one',tracking=dict(fps=6,frames=[dict(team=[],other=[]) for _ in range(90)]),
                       motion=dict(analysis_eligible=False,track_key='one',live_samples=list(range(60,90)),boundaries=[]))
        self.cov=dict(clock_complete=True,teams_match=True,clock_reset=False,
                      clock_timeline=[[10,2700]],score_changes=[])

    def test_only_describes_loss(self):
        raw=deepcopy(self.data)
        self.assertEqual(annotate(self.data,self.cov)[0]['context'],'half_start')
        del self.data['motion']['hud_losses']
        self.assertEqual(raw,self.data)

    def test_no_inference_on_uncertain_binding(self):
        self.assertEqual(annotate(self.data,dict(self.cov,teams_match=False))[0]['context'],'unreadable')
        self.data['motion']['track_key']='other'
        self.assertEqual(annotate(self.data,self.cov),[])

    def test_score_near_and_after(self):
        self.cov.update(clock_timeline=[],score_changes=[dict(timestamp_s=11,score='1-0')])
        self.assertEqual(annotate(self.data,self.cov)[0]['context'],'score_change')
        self.cov['score_changes'][0]['timestamp_s']=3
        self.assertEqual(annotate(self.data,self.cov)[0]['context'],'after_goal')
        self.data['motion']['live_samples'].insert(0,58)
        self.assertEqual(annotate(self.data,self.cov)[0]['context'],'unreadable')

    def test_cut_and_visible_opponent(self):
        self.data['motion']['boundaries']=[70]
        self.data['tracking']['frames'][75]['other']=[[30,20,1]]
        self.assertEqual([(p['first'],p['last']) for p in annotate(self.data,self.cov)],[(60,69),(70,74),(76,89)])
