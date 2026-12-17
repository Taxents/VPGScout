from unittest import TestCase,skipUnless
from types import SimpleNamespace
from copy import deepcopy
from .baseline import LAB
from .ball_data import read
from .radar_world import directions,meters,reconstruct,_continuous
from .camera_pitch import transform,rectify,calibration
from .radar_route import quality,eligible,changes


def fixture():
    n=14
    frames=[dict(team=[[13,200 if i<7 else 18,64,1,.97]]+
                       [[k,110+k*5,12+6*k,1,.94] for k in range(4,8)],
                 other=[[70,40,1],[90,55,2],[60,88,3]],ball=[101,65]) for i in range(n)]
    slots=[dict(symbol=13,role='GK',margin=6,clear=4)]
    tr=dict(side=1,start=50,fps=6,opening_mode='rings',slots=slots,frames=frames)
    players=[dict(uid=i,name='name'+str(i),side=1) for i in range(4,15)]
    candidates=[dict(vpg_user_id=k,role='role'+str(k),symbol=k) for k in range(4,9)]
    camera=[dict(symbol=4,checked=True,agreements=[[1,1,1],[2,1,1]],reads=[[1,100,100,35,.9]])]
    data=dict(tracking=tr,track_key='run',camera_tracks=camera,match_id=8,lobby=dict(side=1),
              players=players,review_players=candidates,control=dict(track_key='run',spans=[]),
              camera=dict(model='model',kit_basis='scoreboard',events=[]))
    detail=dict(match_id=8,model='model',changes=[],live=[True]*n,ball=[None]*n,
        contact_points=[None]*n,cuts=[7],offset=50,fps=6)
    return data,detail


class TestGeometry(TestCase):
    def test_halves_and_live_boundaries(self):
        data,d=fixture()
        r=reconstruct(data,d)
        self.assertEqual(r.orientation,[False]*7+[True]*7)
        self.assertGreater(r.frames[0].away_players[0].x_m,95)
        self.assertGreater(r.frames[-1].away_players[0].x_m,95)
        self.assertNotEqual(r.frames[6].home_players[0].track_id,r.frames[7].home_players[0].track_id)
        self.assertEqual(r.summary['candidate_samples'],{4:7})
        self.assertEqual(r.summary['both_eight'],0)
        self.assertFalse(quality(r))
        self.assertFalse(any(p.username for f in r.frames for p in f.away_players+f.home_players))
        d['live'][3]=False
        r=reconstruct(data,d)
        self.assertFalse(r.frames[3].away_players)
        self.assertIsNone(r.frames[3].ball)
        self.assertEqual(r.summary['candidate_samples'],{4:3})

    def test_direction_unknown(self):
        data,d=fixture()
        tr=data['tracking']
        tr['frames'][2]['team'][0][1]=17
        self.assertEqual(directions(tr,d['live'],set(d['cuts']))[:7],[None]*7)
        tr['slots'][0]['clear']=1
        self.assertIsNone(reconstruct(data,d))

    def test_disputed_and_ambiguous_never_named(self):
        data,d=fixture()
        data['disputed_tracks']=[dict(symbol=4,first=3,last=4)]
        self.assertNotIn(3,next(iter(reconstruct(data,d).identities.values()))['samples'])
        data['review_players'][0]['tentative']=True
        self.assertFalse(reconstruct(data,d).identities)
        data['lobby']['side']=0
        self.assertIsNone(reconstruct(data,d))

    def test_mismatch(self):
        for key,value in [('offset',1),('fps',7),('model','other'),('match_id',9),('ball',[])]:
            data,d=fixture()
            d[key]=value
            with self.assertRaises(ValueError):reconstruct(data,d)

    def test_identity_conflict(self):
        data,d=fixture()
        data['review_players'][1]['vpg_user_id']=4
        self.assertIsNone(reconstruct(data,d))

    def test_camera_is_optional(self):
        data,d=fixture()
        del data['camera_tracks']
        self.assertFalse(reconstruct(data,d).identities)
        data['tracking']['opening_mode']='triangles'
        self.assertIsNone(reconstruct(data,d))

    def test_transform(self):
        model=dict(lens=0,ratio=.5,scale=.1)
        fn=transform([[180,120,81,34,4],[680,370,131,84,5]],model)
        self.assertEqual(fn(480,270),(111,64))
        self.assertIsNone(fn(50,520))
        self.assertIsNone(transform([[0,0,50,80,4]],model))
        self.assertIsNone(transform([[180,120,81,34,4],[680,370,191,84,5]],model))
        self.assertIsNone(transform([[180,120,81,34,4],[220,130,85,36,5]],model))
        self.assertEqual(meters(14,11,True),(105,68))
        with self.assertRaises(ValueError):meters(114,125)

    def test_no_interpolation(self):
        points=[(1,1,1),(2,2,2),(4,4,4),(5,30,30),(10,32,31)]
        self.assertEqual(list(_continuous(points,6,12,1,.36)),[0,1,2])

    def test_worker_selection(self):
        lobby=dict(slots=[dict(uid=k,exact_reads=2) for k in range(1,6)])
        symbols=dict(layout='circles',rows=[[]])
        self.assertTrue(eligible(symbols,lobby,True,'balanced',False,'1-0'))
        self.assertTrue(eligible(symbols,lobby,True,'balanced',True,'1-0'))
        for mode,keep,verified in [('full',False,True),('eco',False,True),('balanced',False,False)]:
            self.assertFalse(eligible(symbols,lobby,verified,mode,keep,'1-0'))
        self.assertFalse(eligible(symbols,None,True,'balanced',False,'1-0'))
        self.assertFalse(eligible(dict(symbols,layout='triangles'),lobby,True,'balanced',False,'1-0'))

    def test_gates(self):
        good=dict(live=100,both_eight=75,oriented=90,calibrated=45,ball_sources=dict(radar=35),candidates=4)
        self.assertTrue(quality(SimpleNamespace(summary=good)))
        for key in ('both_eight','oriented','calibrated','candidates','ball_sources'):
            self.assertFalse(quality(SimpleNamespace(summary=dict(good,**{key:{} if key=='ball_sources' else 0}))))

