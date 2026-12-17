from unittest import TestCase
from copy import deepcopy
from .test_radar_world import fixture
from .radar_world import reconstruct
from .position_review import keeper_anchor,keeper_points,chunks,windows,build
from .review_index import validate_positions,Revision


class PositionReview(TestCase):
    def setUp(self):
        data,d=fixture()
        self.data=data
        self.detail=d
        tr=data['tracking']
        slot=tr['slots'][0]
        slot.update(uid=13,exact_reads=2,exact_times=[31,34],reads=6)
        data['lobby']['slots']=[slot.copy()]
        data['control']['control_key']='a'
        data['players'][9]['role']='GK'
        data['review_players'].append(dict(vpg_user_id=13,role='GK',symbol=13))
        for i,row in enumerate(tr['frames']):
            row['team'].append([12,155,48,1,.95])
            row['other'].extend([[20 if i<7 else 204,64,4],[100,72,5],[120,90,6]])
        self.result=reconstruct(data,d)
        self.player=dict(uid=13,team='AWAY',intervals=[],events=[],observed_samples=0)
        self.log=dict(track_key='run',control_key='a',samples=14,fps=6,players=[self.player])

    def test_positions_without_contact_or_profile_credit(self):
        self.assertEqual(keeper_anchor(self.data),(13,13))
        before=deepcopy(self.result.identities)
        build(self.data,self.result,self.log)
        r=self.player['position_review']
        self.assertEqual(r['intervals'],[[0,7],[7,14]])
        self.assertEqual([x['kind'] for x in r['clips']],['Held position']*2)
        self.assertEqual(self.result.identities,before)
        self.assertFalse(r['action_eligible'])
        self.assertEqual(self.player['observed_samples'],0)
        self.assertEqual(self.player['events'],[])
        validate_positions(self.data,self.player,Revision.from_report(self.data))
        r['clips'][0]['last']=7
        with self.assertRaises(ValueError):validate_positions(self.data,self.player,Revision.from_report(self.data))

    def test_weak_or_duplicate_lobby_and_roster(self):
        s=self.data['lobby']['slots'][0]
        for field,value in [('conflict',True),('uid',4),('exact_times',[31,31]),('exact_reads',1)]:
            data=deepcopy(self.data)
            data['lobby']['slots'][0][field]=value
            self.assertIsNone(keeper_anchor(data))
        self.data['lobby']['slots'].append(s.copy())
        self.assertIsNone(keeper_anchor(self.data))
        self.data['lobby']['slots'].pop()
        self.data['players'][1]['role']='GK'
        self.assertIsNone(keeper_anchor(self.data))

    def test_ambiguous_marker_missing_opposite_end_or_dispute(self):
        self.data['tracking']['frames'][1]['team'].append([13,190,44,2,.98])
        self.data['disputed_tracks']=[dict(symbol=13,first=3,last=4)]
        self.result.frames[5].home_players.clear()
        points=list(keeper_points(self.data,self.result,13))
        self.assertTrue({1,3,4,5}.isdisjoint(x[0] for x in points))

    def test_breaks_and_direction(self):
        points=[(i,1,i,20) for i in range(7)]
        self.assertEqual(list(windows(points,6,False)),[(0,6,'Advance')])
        self.assertEqual([len(s) for s in chunks(points,{3},6)],[3,4])
        points[4]=(4,1,25,20)
        self.assertEqual([len(s) for s in chunks(points,set(),6)],[4,1,2])
        points.pop(4)
        self.assertEqual([len(s) for s in chunks(points,set(),6)],[4,2])



class Context(TestCase):
    def setUp(self):
        from .position_review import PassageContext
        from types import SimpleNamespace
        world=SimpleNamespace(frames=[SimpleNamespace(is_live=i!=31) for i in range(50)],cuts={11})
        log=dict(fps=6,changes=[dict(interval=[8,10],event=0,team='HOME',status='unresolved'),
             dict(interval=[16,18],event=1,team='AWAY',status='possible change'),
             dict(interval=[30,33],event=2,team='AWAY',status='unresolved')])
        self.ctx=PassageContext(world,log,{10:'HOME',12:'AWAY',16:'HOME',19:'AWAY',24:'AWAY',33:'HOME'})

    def test_partial_control_without_inference(self):
        clip=dict(first=14,last=20)
        self.ctx.attach(clip,1)
        self.assertEqual(clip['prior'],[12,'Team'])
        self.assertEqual(clip['next'],[24,'Team'])
        self.assertNotIn('control',clip)
        self.assertEqual(clip['control_samples'],[1,1])
        self.assertEqual([x['event'] for x in clip['changes']],[1])

    def test_never_cross_cut_or_outage(self):
        clip=dict(first=11,last=17)
        self.ctx.attach(clip,0)
        self.assertNotIn('prior',clip)
        self.assertEqual(clip['changes'][0]['gaining'],'Opponent')
        clip=dict(first=24,last=30)
        self.ctx.attach(clip,1)
        self.assertNotIn('next',clip)
        clip=dict(first=35,last=41)
        self.ctx.attach(clip,1)
        self.assertNotIn('changes',clip)

