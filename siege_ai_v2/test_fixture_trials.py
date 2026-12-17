import unittest
from collections import Counter
from .path_completion import reachable_edges,estimate
from .replay_motion import distance


class ReachableEdges(unittest.TestCase):
    def run_case(self,values):
        frames=[dict(team=[[0,x,64,s,1]]) for x,s in values]
        def points(t):return frames[t]['team'][0]
        stats=Counter()
        reachable_edges(frames,0,len(frames),'team',0,points,stats)
        estimate(frames,0,len(frames),'team',0,points,{},stats)
        for i,(x,state) in enumerate(values):
            if state<6:self.assertEqual(points(i)[1:4],[x,64,state])
            if state==7:self.assertEqual(points(i)[3],7)
            if i:self.assertLessEqual(distance(points(i)[1:3],points(i-1)[1:3]),2.851)
        return stats

    def test_conflicting_predictions(self):
        stats=self.run_case([(20,1),(21,6),(22,7),(36,6),(39,1)])
        self.assertEqual(stats['withdrawn_forecasts'],2)

    def test_supported_forecasts_stay(self):
        stats=self.run_case([(40,4),(43,6),(44,7),(49,6),(50,1)])
        self.assertEqual(stats['withdrawn_forecasts'],0)

    def test_blind_edge(self):
        self.run_case([(80,1),(81,6),(85,7),(100,6),(100,7)])

    def test_conflicting_goalkeeper_and_outfield_anchors(self):
        from .continuous_replay import bound_edges
        frames=[dict(team=[[0,192 if i<9 else 20,65,6,0]],goal_line={'team':[0]})
                for i in range(42)]
        for i in (0,41):frames[i]['team'][0][3]=1
        bound_edges(frames,0,42,'team',0,[0,41],2.4)
        path=[f['team'][0] for f in frames]
        self.assertEqual([p[3] for p in path],[1]+[7]*40+[1])
        self.assertTrue(all(distance(a[1:3],b[1:3])<2.4 for a,b in zip(path,path[1:])))
        self.assertTrue(all(not f['goal_line']['team'] for f in frames[1:-1]))
