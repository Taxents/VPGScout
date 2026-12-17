from copy import deepcopy
from types import SimpleNamespace as Obj
from unittest import TestCase
from .lane_review import graph,measure,build


def player(tid,x,y):
    return Obj(track_id=tid,x_m=x,y_m=y,source='radar')


def frame():
    home=[player(1,30,30),player(2,50,30),player(3,40,50)]+[player(k,12,30+k) for k in range(4,8)]
    away=[player(20,40,31)]+[player(k,65,10+(k-21)*6) for k in range(21,29)]
    return Obj(home_players=home,away_players=away,is_live=True,control_track=1,
               ball=Obj(x_m=30,y_m=30,source='both'))


class LaneReview(TestCase):
    def setUp(self):
        self.world=Obj(frames=[frame() for _ in range(4)],summary=dict(match_id=1,track_key='a'),
                       orientation=[False]*4,cuts=set())
        self.ledger=dict(fps=6,match_id=1,track_key='a',control_key='b',
                         spans=[dict(team='HOME',samples=list(range(4)))])
        self.log=dict(self.ledger,samples=4,players=[
            dict(uid=101,team='HOME',intervals=[[0,4,2,'team control']]),
            dict(uid=102,team='AWAY',intervals=[[0,4,20,'opponent control']])])

    def routes(self):
        return build(self.world,self.ledger,self.log)['routes']

    def test_geometry_and_competing_routes(self):
        a,b=self.routes()
        self.assertEqual((a['screen_uid'],a['receiver_uid']),(102,101))
        self.assertEqual((a['kind'],a['clearance_m'],a['other_routes']),('One visible screen',1,1))
        self.assertEqual(b['kind'],'Visible space')
        self.assertEqual(a['geometry'][0],[[30,30],[50,30],[40,31],[40,50]])
        self.world.orientation=[True]*4
        self.assertEqual(self.routes()[0]['geometry'][0][0],[75,38])
        self.log['players'][1]['intervals'][0][1]=3
        self.assertIsNone(self.routes()[0]['screen_uid'])

    def test_continuity(self):
        self.world.cuts={2}
        self.assertEqual(self.routes(),[])
        self.world.cuts.clear()
        for attr,value in [('is_live',False),('control_track',None),('ball',None)]:
            f=self.world.frames[1]
            setattr(f,attr,value)
            self.assertFalse(self.routes())
            self.world.frames[1]=frame()
        self.world.frames[2].away_players.pop()
        self.assertFalse(self.routes())

    def test_shared_and_endpoint(self):
        self.assertEqual(measure((0,0),(20,0),{1:(9,1),2:(15,1)})['kind'],'Shared screen')
        self.assertEqual(measure((0,0),(20,0),{1:(19,1)})['kind'],'Receiver closely marked')
        self.assertEqual(measure((0,0),(20,0),{1:(10,2)})['kind'],'Narrow margin')
        self.assertIsNone(measure((0,0),(4,1),{1:(2,1)}))

    def test_team_direction_and_missing_data(self):
        f=frame()
        f.home_players[1].x_m=68
        self.assertNotIn(2,graph(f,'HOME'))
        f.home_players[1].x_m=50
        f.home_players,f.away_players=f.away_players,f.home_players
        for p in f.home_players+f.away_players+[f.ball]:p.x_m=105-p.x_m
        self.assertEqual(graph(f,'AWAY')[2]['kind'],'One visible screen')
        f.ball.source='interpolated'
        self.assertIsNone(graph(f,'AWAY'))
        f.ball.source='both'
        f.home_players[0].track_id=1
        self.assertIsNone(graph(f,'AWAY'))
        self.log['control_key']='new'
        with self.assertRaises(ValueError):self.routes()

    def test_discontinuous_alternative_and_no_mutation(self):
        self.world.frames[1].home_players[2].y_m=56
        before=deepcopy(self.world)
        a,=self.routes()
        self.assertEqual(a['other_routes'],0)
        self.assertEqual(before,self.world)

