from unittest import TestCase
from copy import deepcopy
from .test_radar_world import fixture
from .replay_motion import build
from .radar_world import reconstruct
from .radar_profiles import profiles


class Motion(TestCase):
    def setUp(self):
        self.data,self.detail=fixture()
        self.frames=self.data['tracking']['frames']
        self.detail['contacts']=[None]*len(self.frames)
        for i,f in enumerate(self.frames):
            f['ball']=[80+i,84]
        self.frames[3]['team'].pop(1)
        self.frames[3]['other'].pop(0)
        self.frames[3]['ball']=None

    def motion(self):
        return build(self.data,self.detail)

    def test_weak_endpoint_requires_two_flanks_and_independent_colour(self):
        self.frames[2]['team'][1][4]=.64
        self.frames[4]['team'][1][4]=.68
        m=self.motion()
        self.assertEqual(m['fills'][3]['team'],[[4,130,36,1,0]])
        self.assertTrue(any(s['method']=='motion-supported colour' for s in m['spans']))
        self.assertFalse(m['analysis_eligible'])
        self.detail['cuts']=[5]
        self.assertFalse(self.motion()['fills'].get(3,{}).get('team'))
        self.detail['cuts']=[]
        self.frames[0]['team'][1][4]=self.frames[1]['team'][1][4]=.7
        self.assertFalse(self.motion()['fills'][3]['team'])

    def test_weak_endpoint_rejects_reversal_crowding_and_inactive_flank(self):
        self.frames[2]['team'][1][4]=.69
        self.detail['live'][0]=False
        self.assertFalse(self.motion()['fills'][3]['team'])
        self.detail['live'][0]=True
        self.frames[1]['team'][1][1]+=8
        self.assertFalse(self.motion()['fills'][3]['team'])
        self.frames[1]['team'][1][1]-=8
        self.frames[4]['other'].append([129,36,91])
        self.assertFalse(self.motion()['fills'][3]['team'])

    def test_anonymous_rivals_compete_on_both_sides(self):
        from .bridge_competition import wins
        a={0:(60,40),1:(60,40),2:(60,40)}
        b={4:(67,40),5:(67,40),6:(67,40)}
        left={0:(67,40),1:(67,40),2:(67,40)}
        right={4:(60,40),5:(60,40),6:(60,40)}
        self.assertTrue(wins(a,right,2,4,[a,left],[b,right]))
        self.assertFalse(wins(a,b,2,4,[a,left],[b]))
        self.assertFalse(wins(a,b,2,4,[a],[b,right]))
        self.assertFalse(wins(a,right,2,4,[a],[right,dict(right)]))

    def test_anonymous_wrong_return_is_withheld(self):
        for i in range(4,len(self.frames)):
            for p in self.frames[i]['other']:
                if p[2]==1:p[0]+=6
            self.frames[i]['other'].append([70,40,91])
        m=self.motion()
        self.assertFalse(m['fills'][3]['other'])
        self.assertGreater(m['ambiguous_other_gaps'],0)
        self.assertTrue(m['fills'][3]['team'])

    def test_fill_without_mutation(self):
        before=deepcopy(self.data)
        self.assertEqual(self.motion()['fills'][3],dict(team=[[4,130,36,1,0]],other=[[70,40,1]],ball=[83,84]))
        self.assertEqual(before,self.data)

    def test_live_and_cut(self):
        self.detail['cuts']=[4,7]
        self.assertFalse(self.motion()['fills'])
        self.detail['cuts']=[7]
        self.detail['live'][3]=False
        self.assertFalse(self.motion()['fills'])

    def test_dispute_or_segment_change(self):
        self.data['disputed_tracks']=[dict(first=3,last=3,symbol=4)]
        self.assertFalse(self.motion()['fills'][3]['team'])
        self.data['disputed_tracks']=[]
        self.frames[4]['team'][1][3]=10
        self.assertFalse(self.motion()['fills'][3]['team'])

    def test_contact_breaks_ball(self):
        self.detail['contacts'][3]='AWAY'
        self.assertIsNone(self.motion()['fills'][3]['ball'])

    def test_large_jump_and_crossing(self):
        self.frames[4]['team'][1][1]=182
        self.frames[3]['other'].append([71,40,33])
        self.assertEqual(self.motion()['counts'],{'ball':1})

    def test_no_overwrite_weak_detection(self):
        self.frames[3]['team'].append([4,130,36,1,.1])
        self.assertFalse(self.motion()['fills'][3]['team'])

    def test_source_mismatch(self):
        self.detail['offset']+=1
        with self.assertRaises(ValueError):self.motion()

    def test_no_gap_longer_than_budget(self):
        for i in [1,2,4]:self.frames[i]['team'].pop(1)
        self.frames[4]['ball']=None
        self.assertNotIn('team',self.motion()['counts'])
        self.assertNotIn('ball',self.motion()['counts'])


    def extended(self):
        self.detail['cuts']=[]
        for i in range(3,9):
            if i!=3:self.frames[i]['team'].pop(1)
        return self.motion()

    def test_one_second_only_with_independent_flanks(self):
        m=self.extended()
        self.assertFalse(m['analysis_eligible'])
        self.assertEqual(m['counts']['team'],6)
        self.assertIn(dict(kind='team',key=(4,1),left=2,right=9,method='linear',flank_checked=True),m['spans'])
        self.frames[1]['team'][1][1]+=9
        self.assertNotIn('team',self.motion()['counts'])

    def test_one_second_never_across_boundary_or_dispute(self):
        self.extended()
        self.detail['cuts']=[10]
        self.assertNotIn('team',self.motion()['counts'])
        self.detail['cuts']=[]
        self.data['disputed_tracks']=[dict(first=1,last=1,symbol=4)]
        self.assertNotIn('team',self.motion()['counts'])

    def test_crowded_anchor_and_absent_contact_metadata(self):
        self.frames[2]['other'].append([129,36,81])
        self.detail['contacts']=[None]
        m=self.extended()
        self.assertNotIn('team',m['counts'])
        self.assertNotIn('ball',m['counts'])
        self.assertIn(3,m['ball_stops'])

    def test_missing_opponent_flank_or_close_rival(self):
        self.frames[1]['other'].pop(0)
        self.assertNotIn('other',self.motion()['counts'])
        self.frames[1]['other'].append([70,40,1])
        self.frames[4]['other'].append([73,40,9])
        self.assertNotIn('other',self.motion()['counts'])

    def test_duplicate_opposition_id_remains_unresolved(self):
        self.frames[3]['other'].extend([[180,80,1],[190,80,1]])
        self.assertNotIn('other',self.motion()['counts'])


class Profiles(TestCase):
    def test_one_candidate_no_anonymous_or_unconfirmed_touch(self):
        data,d=fixture()
        r=reconstruct(data,d)
        ledger=dict(track_key='run',match_id=8,samples={'live':14},fps=6,spans=[])
        event=dict(category='PASS',action='PASS_GROUND',team='AWAY',timestamp_s=.5,track_id=1,
                   is_first_time=True,event_id=1)
        p=profiles(r,ledger,data['players'],[event])
        self.assertEqual(list(p),['name4 ?'])
        self.assertFalse(p['name4 ?']['identity_supported'])
        self.assertEqual(p['name4 ?']['review_events'],[])
        self.assertIsNone(event['is_first_time'])
        self.assertIsNone(event['ball_height_z_m'])
        ledger['track_key']='different'
        with self.assertRaises(ValueError):profiles(r,ledger,data['players'],[event])

