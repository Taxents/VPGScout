from unittest import TestCase
from .test_radar_world import fixture
from .radar_world import reconstruct
from .radar_profiles import profiles
from .radar_route import changes
from .match_evidence import build,possession_context


class Attribution(TestCase):
    def setUp(self):
        self.data,self.detail=fixture()
        self.world=reconstruct(self.data,self.detail)
        self.roster=self.data['players']
        self.tid=next(iter(self.world.identities))
        for f in self.world.frames[:4]:f.control_track=self.tid
        self.span=dict(first=0,team='AWAY',samples=[0,1,2,3],marker=dict(
            vpg_user_id=4,symbol=4,role='role4',samples=[0,1,2,3]))
        self.ledger=dict(track_key='run',match_id=8,samples={'live':14},fps=6,spans=[self.span],
            start=50,control_key='control',events=[dict(reason=None,event=1,vod_s=50,team='AWAY',
            previous_team='HOME',first=0,last=2,after_span=0,gains=dict(vpg_user_id=4,samples=[1,2],basis='test'))])

    def event(self):
        return dict(category='CARRY',action='CARRY',timestamp_s=0,end_s=.5,track=self.tid,
                    event_id=1,team='AWAY',candidate_vpg_user_id=4,player_username='stale')

    def check(self,e):
        return profiles(self.world,self.ledger,self.roster,[e])['name4 ?']['review_events']

    def test_exact_control(self):
        self.assertEqual(self.check(self.event()),[1])
        self.world.frames[1].control_track=None
        e=self.event()
        self.assertEqual(self.check(e),[])
        self.assertNotIn('candidate_vpg_user_id',e)
        self.assertEqual(e['player_username'],'Unknown')

    def test_wrong_track_or_gap(self):
        e=self.event()
        e['track']=999
        for f in self.world.frames[:4]:f.control_track=999
        self.assertEqual(self.check(e),[])
        self.world.cuts.add(2)
        e.update(category='RUN',duration_s=.5,track_id=self.tid)
        self.assertEqual(self.check(e),[])

    def test_duplicate_account(self):
        from types import SimpleNamespace
        for i in (1,2):self.world.frames[i].ball=SimpleNamespace(source='camera_contact',x_m=10,y_m=5)
        self.assertIsNone(changes(self.ledger,self.world.frames,self.roster)[0]['candidate_vpg_user_id'])
        self.assertEqual(changes(self.ledger,self.world.frames,self.roster,self.world.identities)[0]['candidate_vpg_user_id'],4)
        self.roster.append(dict(uid=4,name='other',side=0))
        self.assertIsNone(changes(self.ledger,self.world.frames,self.roster)[0]['candidate_vpg_user_id'])
        self.assertIsNone(changes(self.ledger,self.world.frames,self.roster,self.world.identities)[0]['candidate_vpg_user_id'])
        self.assertIsNone(possession_context(self.ledger,self.roster)[0]['recovery'])
        self.assertIsNone(reconstruct(self.data,self.detail))

    def test_stale_recovery_removed(self):
        e=dict(category='DEFENSIVE',action='POSSESSION_WON',timestamp_s=0,team='AWAY',vod_s=50,
               control_key='control',control_event=1,event_id=5,candidate_vpg_user_id=4,player_username='stale')
        self.assertEqual(self.check(e),[])
        self.assertIsNone(e['candidate_vpg_user_id'])
        self.assertEqual(e['player_username'],'Unknown')
        self.assertEqual(possession_context(self.ledger,self.roster)[0]['recovery']['status'],'unlinked at contact')

    def test_no_overwriting_parallel_tracks(self):
        p=profiles(self.world,self.ledger,self.roster,[])
        self.world.identities[999]=self.world.identities[self.tid]
        p['name4 ?']['tracks'].append(999)
        with self.assertRaisesRegex(ValueError,'Ambiguous player interval'):
            build(self.world,self.ledger,self.roster,p,[])


class ReviewIndex(TestCase):
    def setUp(self):
        from .review_index import review_index
        self.read=review_index
        self.data,self.detail=fixture()
        self.data['control']['control_key']='a'
        self.log=dict(schema=1,status='review only',match_id=8,track_key='run',control_key='a',
                      samples=14,start_s=50,fps=6,event_index={1:[51,'CARRY']},players=[
            dict(uid=p['uid'],name=p['name'],team='AWAY',observed_samples=14,intervals=[[0,14,i,'team control']],
                 events=[1] if i==1 else []) for i,p in enumerate(self.data['players'])])

    def test_round_trip(self):
        import json
        self.assertEqual(self.read(self.data,json.loads(json.dumps(self.log)))['players'][1]['events'],[[6,'CARRY',1]])

    def test_stale(self):
        for k,v in [('match_id',9),('track_key','x'),('control_key','x'),('fps',7),('start_s',51),('samples',16)]:
            with self.assertRaises(ValueError):self.read(self.data,dict(self.log,**{k:v}))

    def test_double_credit_and_out_of_bounds(self):
        self.log['players'][0]['events']=[1]
        with self.assertRaises(ValueError):self.read(self.data,self.log)
        self.log['players'][0]['events']=[]
        self.log['event_index'][1][0]=80
        with self.assertRaises(ValueError):self.read(self.data,self.log)

    def test_gaps_and_wrong_side(self):
        p=self.log['players'][0]
        p['team']='HOME'
        with self.assertRaises(ValueError):self.read(self.data,self.log)
        p['team']='AWAY'
        p['intervals'][0][0]=1
        with self.assertRaises(ValueError):self.read(self.data,self.log)
