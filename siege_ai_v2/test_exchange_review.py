from unittest import TestCase
from copy import deepcopy
from .exchange_review import audit,approach,snapshots
from .ball_timeline import camera_estimates


class Review(TestCase):
    def setUp(self):
        self.d=dict(match_id=1,model='x',offset=10,fps=6,live=[True]*9,cuts=[],stationary=[],
                    contacts=['HOME','HOME',None,None,'AWAY',None,'AWAY','AWAY',None],
                    ball=[[100+20*i,80,.97] for i in range(9)],context=[[0,1,None],[1,1,None]])
        self.l=dict(match_id=1,model='x',start=10,fps=6,samples={'all':9},control_key='test',
                    spans=[dict(team='HOME',first=0,last=1,samples=[0,1]),
                           dict(team='AWAY',first=6,last=7,samples=[6,7])],events=[])
        self.event=dict(team='AWAY',previous_team='HOME',first=1,last=6,event=0)

    def test_contact_order(self):
        original=deepcopy((self.d,self.l))
        row,=audit(self.d,self.l)['episodes']
        self.assertEqual((row['travel_to'],row['arrival'],row['second_contact']),(4,6,7))
        self.assertEqual(row['contacts_between'],[[4,'AWAY']])
        self.assertIsNone(row['decisive_winner'])
        self.assertIsNone(row['loss_responsibility'])
        self.assertEqual(original,(self.d,self.l))
        self.d['ball'][2]=None
        self.assertIsNone(audit(self.d,self.l)['episodes'][0]['travel_to'])

    def test_link_conflict_and_overlap(self):
        self.l['events']=[self.event]
        self.assertEqual(audit(self.d,self.l)['counts'],{'both':1})
        self.l['events'].append(dict(self.event,event=1))
        result=audit(self.d,self.l)
        self.assertEqual(result['counts'],{'adjacent':1,'camera':2})
        self.assertEqual(result['episodes'][0]['overlaps'],[0,1])
        self.l['events'][1]['event']=0
        with self.assertRaises(ValueError):audit(self.d,self.l)

    def test_interruption(self):
        self.d['cuts']=[4]
        self.assertEqual(audit(self.d,self.l)['episodes'],[])
        self.l['events']=[self.event]
        row,=audit(self.d,self.l)['episodes']
        self.assertIsNone(row['play'])
        self.assertEqual(row['reason'],'Separate views')
        self.assertEqual(row['contacts_between'],[])

    def test_invalid_span_and_revision(self):
        with self.assertRaises(ValueError):audit(self.d,dict(self.l,start=20))
        self.l['spans'][1].update(first=100,last=101,samples=[100,101])
        with self.assertRaises(ValueError):audit(self.d,self.l)

    def test_snapshots_no_future_or_stale(self):
        a,b,c=snapshots(0,6,60,{10:'HOME',27:'AWAY',31:'AWAY',59:'HOME'})
        self.assertEqual(a['sample'],10)
        self.assertEqual(b['gap'],'No nearby control')
        self.assertEqual(c['gap'],'View ended')

    def test_motion_direction_and_gaps(self):
        def samples(step,carry):
            return [(i,(i*step,0),(6-i*carry,0)) for i in range(3)]
        self.assertEqual(approach(samples(1,0),6)['kind'],'Opponent moved towards ball')
        self.assertEqual(approach(samples(0,1),6)['kind'],'Ball moved towards opponent')
        self.assertIsNone(approach(samples(1,0),12))
        self.assertIsNone(approach(samples(1,0)[:2]+[(6,(3,0),(6,0))],6))

    def test_spike_never_overrides_contact_cut_or_strong_peak(self):
        self.d['contacts']=[None]*9
        self.d['ball'][4]=[260,200,.6]
        self.assertEqual(camera_estimates(self.d,set()),{4:[180,80]})
        self.assertEqual(camera_estimates(self.d,{5}),{})
        self.d['contacts'][3]='HOME'
        self.assertEqual(camera_estimates(self.d,set()),{})
        self.d['contacts'][3]=None
        self.d['ball'][4][2]=.91
        self.assertEqual(camera_estimates(self.d,set()),{})


    def test_collection_requires_continuity_and_unique_switch(self):
        from types import SimpleNamespace as Obj
        from .exchange_review import collection_relation
        def p(k,x,source='radar'):
            return Obj(track_id=k,x_m=x,y_m=0,source=source)
        world=Obj(cuts=set(),frames=[Obj(is_live=True,home_players=[p(1,8),p(2,0)] if i==0 else
                   [p(1,8),p(3,.5,'camera_foot')],control_track=3 if i>=2 else None) for i in range(4)])
        def link(k=2):
            return collection_relation(world,dict(last=0,team='HOME',track_id=k),dict(team='HOME',samples=[2,3]),6)
        self.assertEqual(link()['switch'],1)
        self.assertEqual(link(1)['kind'],'Separate tracks at collection')
        world.frames[0].home_players.append(p(4,2))
        self.assertIsNone(link())
        world.frames[0].home_players.pop()
        world.cuts.add(1)
        self.assertIsNone(link())
        world.cuts.clear()
        world.frames[3].control_track=None
        self.assertIsNone(link())
        world.frames[3].control_track=3
        world.frames[0].home_players[1]=p(3,0)
        self.assertEqual(link(3)['kind'],'Same track at collection')


    def test_brief_touch_does_not_create_two_changes(self):
        self.l['spans'][1]['team']='HOME'
        self.d['contacts'][6:8]=['HOME','HOME']
        result=audit(self.d,self.l)
        self.assertEqual(result['episodes'],[])
        row,=result['interruptions']
        self.assertEqual(row['contacts'],[4])
        self.assertEqual(row['opponent'],'AWAY')
        self.d['cuts']=[3]
        self.assertFalse(audit(self.d,self.l)['interruptions'])
        self.d['cuts']=[]
        self.d['ball'][4]=None
        self.assertFalse(audit(self.d,self.l)['interruptions'])

