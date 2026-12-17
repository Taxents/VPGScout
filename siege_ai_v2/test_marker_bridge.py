from unittest import TestCase
from copy import deepcopy
from .marker_bridge import bridge


class MarkerBridge(TestCase):
    def setUp(self):
        self.tr=dict(fps=6,frames=[dict(team=[[5,100+i,60,8,.95]]) for i in range(7)])
        self.tr['frames'][3]['team']=[]
        self.path=dict(segment=45,agreements=[[2,8,1],[4,8,2]])
        self.reads={(3,5):[(self.path,510,270)]}
        # Radar = camera * 0.1 plus translation.
        self.rows={3:[(180,170,70,50,1),(780,270,130,60,2),(280,370,80,70,3)]}
        self.blocked=set()
        self.ctx=self.rows,dict(lens=0,ratio=1,scale=.1),self.reads,self.blocked

    def predict(self,boundaries=()):
        return bridge(self.tr,self.ctx,5,2,4,set(boundaries))

    def test_reconstruct_without_changing_observed_dots(self):
        before=deepcopy(self.tr)
        result=self.predict()
        self.assertEqual(result['points'],[[103,60]])
        self.assertEqual(result['sightings'],[2,4])
        self.assertFalse(result['action_eligible'])
        self.assertEqual(self.tr,before)

    def test_reject_cuts_duplicates_and_identity_overlap(self):
        self.assertIsNone(self.predict([3]))
        self.assertIsNone(self.predict([4]))
        self.blocked.add((3,5))
        self.assertIsNone(self.predict())
        self.blocked.clear()
        self.tr['frames'][3]['team']=[[5,103,60,8,.5]]
        self.assertIsNone(self.predict())
        self.tr['frames'][3]['team']=[[9,102,61,8,.9]]
        self.assertIsNone(self.predict())
        self.tr['frames'][3]['team']=[]
        self.reads[3,5]*=2
        self.assertIsNone(self.predict())

    def test_independent_sightings_and_marker_exclusion(self):
        self.path['agreements']=[[3,8,1]]
        self.assertIsNone(self.predict())
        self.path['agreements']=[[2,9,1]]
        self.assertIsNone(self.predict())
        self.path['agreements']=[[2,8,1]]
        self.rows[3][0]=(180,170,70,50,5)
        self.assertIsNone(self.predict())

    def test_simultaneous_estimates_are_order_independent(self):
        from .marker_bridge import conflicts
        def player(k,x):
            return dict(position_review=dict(symbol=k,bridges=[dict(first=2,points=[[x,60]])]))
        players=[player(5,103),player(7,104)]
        motion={'fills':{}}
        rejected=conflicts(self.tr,motion,players)
        self.assertEqual(len(rejected),2)
        self.assertEqual(rejected,conflicts(self.tr,motion,players[::-1]))
        motion['fills']['3']={'team':[[5,103,60,8,0]]}
        self.assertFalse(conflicts(self.tr,motion,players[:1]))
        self.assertEqual(len(conflicts(self.tr,motion,players[1:])),1)
