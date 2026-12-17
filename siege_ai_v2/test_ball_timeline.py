from copy import deepcopy
from unittest import TestCase
from .ball_timeline import decode


class Timeline(TestCase):
    def setUp(self):
        n=8
        self.d=dict(match_id=1,model='test',offset=123,fps=6,live=[True]*n,cuts=[],stationary=[],
            feet=[[[100+5*i,200,40,'HOME']] for i in range(n)],ball=[[103+5*i,199,.97] for i in range(n)],
            contacts=[None]*n,contact_points=[None]*n)
        self.l=dict(match_id=1,model='test',control_key='control',track_key='track',start=123,fps=6,
                    samples={'unassigned':n},spans=[])

    def test_motion_does_not_promote_control(self):
        before=deepcopy((self.d,self.l))
        out=decode(self.d,self.l)
        self.assertEqual(out['counts'],{'motion_HOME':8})
        self.assertFalse(out['action_eligible'])
        self.assertEqual(before,(self.d,self.l))

    def test_crowding_and_body_change(self):
        self.d['feet'][3].append([118,200,40,'AWAY'])
        self.d['feet'][4][0][-1]='AWAY'
        out=decode(self.d,self.l)
        self.assertEqual(out['counts'],{'motion_HOME':6,'crowded':1,'visible':1})
        self.assertEqual(out['intervals'][1],[3,4,'crowded'])

    def test_ball_passing_by_or_no_feet(self):
        self.d['ball']=[[90+15*i,199,.99] for i in range(8)]
        for row in self.d['feet']:row[0][0]=110
        self.assertNotIn('motion_HOME',decode(self.d,self.l)['counts'])
        del self.d['feet']
        self.assertEqual(decode(self.d,self.l)['counts'],{'visible':8})

    def test_weak_sighting_and_boundary(self):
        self.d['cuts']=[2]
        self.d['ball'][4]=None
        self.d['stationary']=[6]
        self.d['live'][7]=False
        self.assertEqual(decode(self.d,self.l)['counts'],dict(visible=5,unseen=1,stationary=1,excluded=1))

    def travel(self):
        self.d['ball']=[[100+19*i,200,.96] for i in range(8)]
        self.d['feet']=[[] for i in range(8)]
        self.l['spans']=[dict(team='HOME',samples=[0,1]),dict(team='AWAY',samples=[6,7])]
        for s in self.l['spans']:
            for i in s['samples']:
                self.d['contacts'][i]=s['team']
                self.d['contact_points'][i]=[100+19*i,200,38]

    def test_travel_not_owned(self):
        self.travel()
        result=decode(self.d,self.l)
        self.assertEqual(result['counts'],dict(HOME=2,travel=4,AWAY=2))
        self.assertEqual(result['travel'],[dict(first=1,last=6,release='HOME',arrival='AWAY',
                        release_window=[0,2],arrival_window=[5,7],exact_touch=False)])

    def test_no_travel_across_cuts_missing_contact_or_reversal(self):
        self.travel()
        for key,value in [('cuts',[3]),('supplemental',[2]),('stationary',[4])]:
            self.assertFalse(decode(dict(self.d,**{key:value}),self.l)['travel'])
        for key,value in [('ball',None),('contacts','AWAY'),('ball',[100,200,.99])]:
            d=deepcopy(self.d)
            d[key][3]=value
            self.assertFalse(decode(d,self.l)['travel'])

    def test_compact_route_same_states_and_no_boxes(self):
        import json
        from .ball_timeline import compact_motion
        self.d['feet'][4].append([123,200,40,'AWAY'])
        expected=decode(self.d,self.l)
        rows=self.d.pop('feet')
        self.d['relative_motion']=json.loads(json.dumps(compact_motion(self.d,rows)))
        self.assertEqual(expected,decode(self.d,self.l))
        self.d['relative_motion']['votes'].append([20,'AWAY'])
        with self.assertRaises(ValueError):decode(self.d,self.l)

    def test_mismatch_and_duplicate_anchor(self):
        self.travel()
        for k,v in [('match_id',4),('start',0),('model','stale'),('fps',7),('control_key',None)]:
            with self.assertRaises(ValueError):decode(self.d,dict(self.l,**{k:v}))
        self.l['spans'].append(self.l['spans'][0])
        with self.assertRaises(ValueError):decode(self.d,self.l)
