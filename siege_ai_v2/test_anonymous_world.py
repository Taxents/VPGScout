import unittest

from .anonymous_world import reconstruct
from .triangle_camera import recover,build


class AnonymousWorld(unittest.TestCase):
    def setUp(self):
        def row():
            return [[[20+100*j+5*k,50,k,195] for k in range(6)] for j in range(2)]
        self.live=[True]*600
        self.solo=dict(layout='triangles',analysis_eligible=False,match_id=12,start=10,fps=6,
                       frames=[row() for _ in self.live],ball=[[50,50] for _ in self.live])
        self.data=dict(solo=self.solo,vod='123',match_id=12)
        self.pair=dict(primary_side=1,status='aligned',analysis_eligible=False,match_id=12,
            primary='123',alternate='456',exact=[4,5],
            periods=[dict(start=t,end=t+40,delta=100) for t in (10,65)],
            passages=[dict(start=t,alternate=t+100,
                shape_controls=[dict(aligned=400,delayed=50,wrong_side=10) for _ in range(2)]) for t in (11,66)])
        self.coverage=dict(opposing_view=self.pair,verified=False,clock_complete=True)

    def world(self):
        return reconstruct(self.data,self.coverage,1,12,'https://www.twitch.tv/videos/123',10,6,self.live,{50})

    def test_sides_breaks_and_estimates(self):
        self.live[33]=False
        self.solo['frames'][12][0][0][3]=0
        self.solo['ball'][25]=[200,110]
        self.solo['ball'][48]=self.solo['ball'][51]=None
        self.solo['cuts']=[60]
        frames,cuts=self.world()
        self.assertEqual(cuts,{50,60})
        self.assertGreater(frames[0].home_players[0].x_m,frames[0].away_players[0].x_m)
        self.assertFalse(frames[33].away_players)
        self.assertEqual(len(frames[12].away_players),5)
        for i in (25,49,50):self.assertIsNone(frames[i].ball)
        self.assertIsNotNone(frames[26].ball)
        for i in (34,50,60):
            self.assertNotEqual(frames[i].home_players[0].track_id,frames[i-2].home_players[0].track_id)

    def test_guard(self):
        for d,k,v in [(self.coverage,'verified',True),(self.coverage,'clock_complete',False),
            (self.pair,'primary_side',0),(self.pair,'primary','999'),(self.pair,'alternate','123'),
            (self.pair,'exact',[3,8]),(self.solo,'layout','discs'),(self.solo,'start',0),
            (self.solo,'analysis_eligible',True),(self.solo,'match_id',123),
            (self.pair['passages'][1]['shape_controls'][0],'delayed',140),
            (self.pair['passages'][0],'alternate',123)]:
            old=d[k]
            d[k]=v
            self.assertIsNone(self.world(),k)
            d[k]=old

    def test_conflicts(self):
        group=self.solo['frames'][4][0]
        group.append(group[0])
        self.assertIsNone(self.world())
        group.pop()
        group.extend([[20+k,60,k,220] for k in range(6,12)])
        self.assertIsNone(self.world())

    def test_gap_requires_anchors_and_clear_route(self):
        points=[[[20+i,40]] for i in range(9)]
        frames=[[[[20+i,40,int(i>4),220]] if i<2 or i>6 else [],[]] for i in range(9)]
        w,=recover(points,frames,set())
        self.assertEqual((w['key'],w['dst'],w['first'],len(w['points'])),(0,1,2,5))
        self.assertFalse(recover(points,frames,{4,5}))
        frames[4][0].append([24,40,9,0])
        self.assertFalse(recover(points,frames,set()))
        self.assertIsNone(build([],[],self.solo,[],set()))

