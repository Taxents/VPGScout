from types import SimpleNamespace as Record
from unittest import TestCase
from copy import deepcopy
from .collection_trace import attach_traces


class Trace(TestCase):
    def setUp(self):
        frames = []
        for i in range(8):
            def player(tid, team, offset):
                return Record(track_id=tid, team=team, source='camera_foot', x_m=i+offset, y_m=0, is_gk=False)
            k = 1 if i < 2 else 2 if i >= 6 else None
            frames.append(Record(is_live=True, control_track=k, home_players=[player(1,'HOME',0 if i<2 else -4)],
                                 away_players=[player(2,'AWAY',.4)],
                                 ball=Record(x_m=i,y_m=0,source='both' if k else 'radar')))
        self.world = Record(frames=frames, cuts=set(), identities={2:dict(vpg_user_id=23, samples=[6,7], symbol=4)})
        self.review = dict(episodes=[dict(prior_span=0, previous_team='HOME', team='AWAY')])
        self.ledger = dict(fps=6, match_id=9, model='m', start=0, spans=[
            dict(team='HOME', last=1, samples=[0,1]), dict(team='AWAY', first=6, samples=[6,7])])
        self.detail = dict(fps=6, match_id=9, model='m', offset=0, stationary=[],
                           contacts=['HOME']*2+[None]*4+['AWAY']*2)
        self.players = [dict(uid=23, side=1)]

    def trace(self):
        attach_traces(self.review,self.world,self.ledger,self.players,self.detail)
        return self.review['episodes'][0].get('trace')

    def test_lead_only(self):
        old = deepcopy((self.world,self.ledger,self.detail))
        t = self.trace()
        self.assertEqual(t['prior']['track_id'],1)
        self.assertEqual(t['collector']['candidate_uid'],23)
        self.assertEqual(t['movement']['samples'],4)
        self.assertFalse(t['action_eligible'])
        self.assertEqual(old,(self.world,self.ledger,self.detail))

    def test_identity_conflicts(self):
        self.players *= 2
        self.assertIsNone(self.trace()['collector']['candidate_uid'])
        self.players = [dict(uid=23,side=0)]
        self.assertIsNone(self.trace()['collector']['candidate_uid'])
        self.players[0]['side']=1
        self.world.identities[2]['samples']=[7]
        self.assertIsNone(self.trace()['collector']['candidate_uid'])

    def test_boundaries(self):
        self.world.cuts.add(5)
        self.assertIsNone(self.trace())
        self.world.cuts.clear()
        self.detail['stationary']=[4]
        self.assertIsNone(self.trace())
        self.detail['stationary']=[]
        self.world.frames[3].is_live=False
        self.assertIsNone(self.trace())
        self.detail['offset']=1
        with self.assertRaises(ValueError):self.trace()

    def test_contact_breaks(self):
        f=self.world.frames[7]
        f.control_track=3
        self.assertIsNone(self.trace()['collector'])
        f.control_track=2
        f.away_players *= 2
        self.assertIsNone(self.trace()['collector'])
        f.away_players=f.away_players[:1]
        f.ball.source='radar'
        self.assertIsNone(self.trace()['collector'])

    def test_independent_observations(self):
        f=self.world.frames[5]
        for attr,value in [('is_gk',True),('source','radar'),('track_id',99),('x_m',20)]:
            p=f.away_players[0]
            prev=getattr(p,attr)
            setattr(p,attr,value)
            self.assertIsNone(self.trace()['movement'])
            setattr(p,attr,prev)
        f.home_players[0].x_m=5.1
        self.assertIsNone(self.trace()['movement'])
        f.home_players[0].x_m=1
        f.ball.source='interpolated'
        self.assertIsNone(self.trace()['movement'])
        f.ball.source='radar'
        self.detail['contacts'][4]='HOME'
        self.assertIsNone(self.trace()['movement'])
        self.detail['contacts'][4]=None
        self.detail['flight_checks']=[dict(sample=4)]
        self.assertIsNone(self.trace()['movement'])

    def test_stationary_and_reversal(self):
        for i in range(2,6):
            f=self.world.frames[i]
            f.ball.x_m=f.away_players[0].x_m=4
            f.home_players[0].x_m=-3
        self.assertIsNone(self.trace()['movement'])
        for i,x in enumerate([2,4,2,4],2):
            f=self.world.frames[i]
            f.ball.x_m=f.away_players[0].x_m=x
        self.assertIsNone(self.trace()['movement'])

