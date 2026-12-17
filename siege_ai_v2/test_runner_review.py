from copy import deepcopy
from math import dist
from types import SimpleNamespace as Record
from unittest import TestCase
from .runner_review import build, closing, validate


def dot(tid,x,y):
    return Record(track_id=tid,x_m=x,y_m=y,source='radar')


class RunnerReview(TestCase):
    def setUp(self):
        frames=[]
        for i in range(7):
            home=[dot(1,60+i,30)]+[dot(2+j,20,5+7*j) for j in range(7)]
            away=[dot(10,60,32),dot(11,68,38-i)]+[dot(12+j,90,4+7*j) for j in range(6)]
            frames.append(Record(home_players=home,away_players=away,is_live=True,ball=None))
        self.world=Record(summary=dict(match_id=1,track_key='t'),frames=frames,cuts=set(),orientation=[False]*7)
        self.ledger=dict(match_id=1,track_key='t',control_key='c',fps=6,spans=[])
        self.log=dict(self.ledger,samples=7,players=[
            dict(uid=55,team='AWAY',intervals=[[0,3,11,'unknown control'],[3,7,11,'team control']])])

    def build(self):
        return build(self.world,self.ledger,self.log)

    def test_second_player_motion_and_unknown_ball(self):
        baseline=deepcopy((self.world,self.ledger,self.log))
        row,=self.build()['clips']
        self.assertEqual(row['kind'],'Second player closed')
        self.assertEqual(row['final_uid'],55)
        self.assertIsNone(row['initial_uid'])
        self.assertGreater(row['defender_closing_m'],2)
        self.assertEqual(row['control_samples'],[0,0])
        self.assertIsNone(row['closest_ball_m'])
        self.assertFalse(self.build()['action_eligible'])
        self.assertEqual(baseline,(self.world,self.ledger,self.log))

    def test_stationary_cover(self):
        for f in self.world.frames:f.away_players[1].y_m=32
        row,=self.build()['clips']
        self.assertEqual(row['kind'],'Runner approached second player')
        self.assertEqual(row['defender_closing_m'],0)

    def test_mirror(self):
        row,=self.build()['clips']
        for f in self.world.frames:
            for p in f.home_players+f.away_players:
                p.x_m,p.y_m=105-p.x_m,68-p.y_m
            f.home_players,f.away_players=f.away_players,f.home_players
        self.world.orientation=[True]*7
        other,=self.build()['clips']
        self.assertEqual(other['geometry'],row['geometry'])
        self.assertEqual(other['team'],'AWAY')
        self.assertIsNone(other['final_uid'])

    def test_control_and_partial_link(self):
        self.ledger['spans']=[dict(team='AWAY',samples=[2,4])]
        self.log['players'][0]['intervals'][0][1]=2
        for f in self.world.frames:f.ball=Record(x_m=80,y_m=30,source='estimated')
        self.world.frames[1].ball.source='both'
        row,=self.build()['clips']
        self.assertIsNone(row['final_uid'])
        self.assertEqual(row['control_samples'],[0,2])
        self.assertEqual(row['ball_samples'],1)

    def test_reject_ambiguous_stale_or_interrupted(self):
        self.world.cuts={4}
        self.assertFalse(self.build()['clips'])
        self.world.cuts.clear()
        f=self.world.frames[3]
        f.away_players.append(dot(99,63,30))
        f.away_players[-1].source='camera_foot'
        self.assertFalse(self.build()['clips'])
        f.away_players.pop()
        f.away_players[0].track_id=11
        self.assertFalse(self.build()['clips'])
        self.log['match_id']=9
        with self.assertRaises(ValueError):self.build()

    def test_motion_decomposition_on_curved_path(self):
        a=[(3,4),(1,3),(4,9),(1,3)]
        b=[(2,7),(1,3),(1,6),(8,9)]
        self.assertAlmostEqual(closing(a,b)+closing(b,a),dist(a[0],b[0])-dist(a[-1],b[-1]))

    def test_corrupted_review(self):
        report=self.build()
        data=dict(tracking=dict(fps=6,frames=[dict(team=[],other=[])]*7,side=1))
        with self.assertRaises(ValueError):validate(data,self.log,report)
        report['action_eligible']=True
        with self.assertRaises(ValueError):validate(data,self.log,report)

