import unittest

from .camera_tracks import tracks, corroborate
from .control_ledger import build, observed


def fixture():
    sides=['HOME']*3+[None]*2+['AWAY']*3
    path=[[x,100,.9] for x in range(50,90,5)]
    event=dict(team='AWAY',previous_team='HOME',previous_s=.333,timestamp_s=.833,vod_s=10.833)
    d=dict(match_id=1,model='test',fps=6,offset=10,ball=path,contacts=sides,
        contact_points=[[x,100,30] if side else None for (x,_,_),side in zip(path,sides)],
        cuts=[],stationary=[],live=[True]*8,changes=[event],
        control_spans=[['HOME',[0,1,2]],['AWAY',[5,6,7]]],
        body_marks=[[i,'AWAY',4,.88,path[i][0],100,30,50,45] for i in range(5,8)])
    tr=dict(side=1,fps=6,start=10,slots=[dict(symbol=4)],
        frames=[dict(team=[[4,42,45,2,.97]],ball=[43,45]) for _ in sides])
    data=dict(match_id=1,vod='123',tracking=tr,camera=dict(model='test',kit_basis='reviewed',
        events=d['changes']),review_players=[dict(symbol=4,vpg_user_id=93,role='RB')])
    data['camera_tracks']=tracks(d,tr,[])
    return data,d


class ControlTest(unittest.TestCase):
    def test_interruption_reports_only_first_unsupported_interval(self):
        from .control_ledger import path_break
        p=[0,0]
        self.assertIsNone(path_break([p,None,None,p],6,0,1,0,3))
        self.assertEqual(path_break([p,None,None,None,p,[400,0]],6,0,1,0,5),('missing',0,4))
        self.assertEqual(path_break([p,[79,0]],6,0,1,0,1),('jump',0,1))
        self.assertIsNone(path_break([p,[78,0]],6,0,1,0,1))
        self.assertEqual(path_break([p]*13,6,0,1,0,12),('long interval',0,12))
        self.assertEqual(path_break([p]*3,6,0,2,0,2),('intervening control',0,2))

    def test_gain_loss_conservation_and_evidence(self):
        data,d=fixture()
        r=build(data,d)
        self.assertEqual(r['status'],'review only')
        self.assertEqual(sum(r['samples'].values()),8)
        self.assertEqual(r['samples'],dict(HOME=3,AWAY=3,unassigned=2))
        self.assertEqual(r['totals']['HOME']['losses'],r['totals']['AWAY']['gains'])
        self.assertEqual(r['totals']['AWAY']['anonymous_gains'],0)
        self.assertEqual(r['events'][0]['gains']['vpg_user_id'],93)
        self.assertEqual(r['events'][0]['recovery_s'],10.833)
        self.assertEqual(r['events'][0]['release_s'],10.333)

    def test_no_lobby_no_name(self):
        data,d=fixture()
        data['review_players']=[]
        r=build(data,d)
        self.assertNotIn('vpg_user_id',r['events'][0]['gains'])
        self.assertEqual(r['totals']['AWAY']['anonymous_gains'],1)
        data['tracking']=None
        self.assertNotIn('gains',build(data,d)['events'][0])

    def test_breaks_and_missing(self):
        for kind in ('stationary','cuts','live','jump'):
            data,d=fixture()
            if kind=='live':d['live'][4]=False
            elif kind=='jump':d['ball'][4][0]+=250
            else:d[kind]=[4]
            result=build(data,d)
            self.assertTrue(result['events'][0]['reason'])
            self.assertEqual(result['totals']['HOME']['losses'],0)

    def test_missing_is_never_filled(self):
        _,d=fixture()
        d['ball'][4]=None
        d['contact_points'][6]=None
        states,_,_=observed(d)
        self.assertEqual(states[4],'missing')
        self.assertEqual(states[6],'unsettled')

    def test_duplicate_and_ambiguous(self):
        data,d=fixture()
        d['changes'].append(d['changes'][0])
        data['tracking']['frames'][5]['team'][0][1]=100
        out=build(data,d)
        self.assertNotIn('gains',out['events'][0])
        self.assertEqual(out['events'][1]['reason'],'Already counted')
        self.assertEqual(out['totals']['AWAY']['gains'],1)

    def test_flyby(self):
        data,d=fixture()
        d['ball'][5][0]-=15
        d['ball'][6][0]+=15
        d['ball'][7][1]-=15
        self.assertTrue(build(data,d)['events'][0]['reason'])

    def test_ball_rebounds_between_contacts(self):
        data,d=fixture()
        d['contact_points'][6]=None
        d['ball'][6][1]+=24
        self.assertTrue(build(data,d)['events'][0]['reason'])

    def test_short_contact_must_have_followup(self):
        data,d=fixture()
        d['control_spans'][1][1].pop()
        d['ball'][-1]=None
        d['contacts'][-1]=None
        self.assertEqual(build(data,d)['events'][0]['reason'],'Ball lost after brief contact')

    def test_depth_drift(self):
        data,d=fixture()
        for i,y in enumerate([97,105,110],5):d['ball'][i][1]=y
        self.assertTrue(build(data,d)['events'][0]['reason'])

    def test_identity_conflict(self):
        data,d=fixture()
        data['camera_tracks'][0]['conflicts']=[[5,1,14.1]]
        self.assertNotIn('gains',build(data,d)['events'][0])

    def test_bindings(self):
        data,d=fixture()
        for key,val in [('match_id',4),('offset',11),('model','changed'),('live',[])]:
            with self.assertRaises(ValueError):build(data,{**d,key:val})
        data['camera']['kit_basis']='unknown'
        with self.assertRaises(ValueError):build(data,d)

    def test_duplicate_cut_gap_and_alternate_layout(self):
        data,d=fixture()
        tr=data['tracking']
        self.assertEqual(len(tracks(d,tr,[])),1)
        self.assertEqual(tracks(d,dict(tr,opening_s=11),[]),[])
        self.assertEqual(tracks(d,tr,[6]),[])
        self.assertEqual(tracks(d,dict(tr,opening_mode='triangles'),[]),[])
        d['body_marks'].append(d['body_marks'][1])
        self.assertEqual(tracks(d,tr,[]),[])

    def test_independent_registration(self):
        # Four other colours determine the projection. Alter only the test dot.
        xy=[(130,100),(450,200),(280,380),(560,420),(300,230)]
        paths=[dict(symbol=k,reads=[[i,x,y,32,.99] for i in range(3)])
               for k,(x,y) in enumerate(xy,4)]
        frames=[dict(team=[[k,20+x/10,10+y/5,1,.95] for k,(x,y) in enumerate(xy,4)]) for _ in range(3)]
        corroborate(paths,dict(frames=frames))
        self.assertTrue(paths[-1]['checked'])
        frames[1]['team'][-1][1]+=40
        corroborate(paths,dict(frames=frames))
        self.assertFalse(paths[-1]['checked'])
        self.assertEqual(len(paths[-1]['conflicts']),1)

    def test_hidden_dot_needs_independent_evidence(self):
        data,d=fixture()
        for row in data['tracking']['frames']:row['team']=[]
        path=data['camera_tracks'][0]
        self.assertNotIn('vpg_user_id',build(data,d)['events'][0]['gains'])
        path.update(checked=True,agreements=[[3,1,2],[4,1,3]])
        self.assertEqual(build(data,d)['events'][0]['gains']['basis'],'nearby position checks')

