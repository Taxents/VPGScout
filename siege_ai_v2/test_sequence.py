import unittest
from copy import deepcopy
import numpy as np
from .baseline import LAB
from .ball_data import read
from .control_ledger import build,observed
from .test_control_ledger import fixture
from .possession_cues import resolve,collect,windows
from .sequence_control import annotate
from .action_context import _paths,_next_control
from .player_evidence import add_controls


def tagged():
    data,d=fixture()
    d['context']=[[i,1,None] for i in [0,1,2,5,6,7]]
    d['cue_version']=1
    d['active_tags']=[[i,d['contacts'][i],*d['contact_points'][i],60,40,20] for i in (0,1,2,5,6,7)]
    # Observed contacts remain but inconsistent depth withholds the prior movement.
    for i in (0,1,2):d['contact_points'][i][1]=115
    return data,d


class Cues(unittest.TestCase):
    def test_ambiguity(self):
        tag=[[55,50,18,5]]
        players=[[55,102,30,'HOME']]
        self.assertEqual(resolve(tag,players)[:4],['HOME',55,102,30])
        self.assertIsNone(resolve(tag,players+[[56,102,30,'AWAY']]))
        self.assertIsNone(resolve(tag*2,players))
        self.assertIsNone(resolve(tag,[[55,67,13,'AWAY']]))
        self.assertIsNone(resolve([[81,50,12,4]],players))

    def test_only_live_windows(self):
        _,d=tagged()
        d['changes']*=2
        d['live']=[True]*22
        d['live'][3]=False
        self.assertEqual(windows(d),[i for i in range(15) if i!=3])
        frames=[np.zeros((540,960,3),np.uint8)]*22
        stats=collect(d,[[[47,70,30,'AWAY']]]*22,frames)
        self.assertEqual(stats['scanned'],14)
        self.assertEqual(d['active_tags'],[])
        d['context']=[[i,0,['AWAY',47,70,30,0]] for i in range(5)]
        self.assertEqual(collect(d,[[]]*22,[None]*22)['scanned'],0)
        with self.assertRaises(ValueError):collect(d,[[]],frames)

    def test_no_change_to_observed_control(self):
        data,d=tagged()
        r=build(data,d)
        self.assertEqual(r['sequence_totals']['AWAY']['gains'],1)
        self.assertEqual(r['sequence_totals']['HOME']['losses'],1)
        self.assertEqual(r['events'][0]['sequence']['gains']['vpg_user_id'],93)
        del d['cue_version']
        old=build(data,d)
        for k in ('totals','samples','seconds'):self.assertEqual(r[k],old[k])
        self.assertNotEqual(r['control_key'],old['control_key'])
        self.assertNotIn('sequence_totals',old)

    def test_unreliable(self):
        for kind in ('cut','stationary','inactive','missing','secondary','jump','conflict','far','one'):
            with self.subTest(kind=kind):
                data,d=tagged()
                if kind=='cut':d['cuts']=[4]
                if kind=='stationary':d['stationary']=[4]
                if kind=='inactive':d['live'][4]=False
                if kind=='missing':d['active_tags']=[]
                if kind=='secondary':d['supplemental']=[5]
                if kind=='jump':d['ball'][4][0]+=300
                if kind=='conflict':d['contacts'][3]='AWAY'
                if kind=='far':
                    for r in d['active_tags']:r[2]+=100
                if kind=='one':d['active_tags']=d['active_tags'][:1]+d['active_tags'][3:]
                self.assertNotIn('sequence',build(data,d)['events'][0])

    def test_deduplicate(self):
        data,d=tagged()
        d['changes']*=2
        r=build(data,d)
        self.assertEqual(sum('sequence' in e for e in r['events']),1)
        data,d=fixture()
        d.update(cue_version=1,active_tags=[])
        r=build(data,d)
        self.assertEqual(r['sequence_totals']['AWAY']['gains'],0)
        self.assertEqual(r['totals']['AWAY']['gains'],1)

    def test_tentative_cannot_get_credit(self):
        data,d=tagged()
        p=data['review_players'][0]
        p.update(tentative=True,clips=[])
        r=build(data,d)
        self.assertEqual(r['sequence_totals']['AWAY']['anonymous_gains'],1)
        add_controls([p],r)
        self.assertFalse(p['clips'])
        self.assertNotIn('exchanges',p)

    def test_evidence_has_exact_match(self):
        data,d=tagged()
        r=build(data,d)
        p=data['review_players'][0]
        p['clips']=[]
        add_controls([p],r)
        self.assertEqual(p['exchanges'],{'gains':[0],'losses':[]})
        self.assertEqual([x['event'] for x in p['clips'] if x['kind']=='possible recovery'],[0])
        data['tracking']['start']=20
        with self.assertRaises(ValueError):build(data,d)


class Actions(unittest.TestCase):
    def sample(self):
        tr=dict(side=0,fps=6,slots=[dict(role='GK',symbol=13,margin=6,clear=3)],
                frames=[dict(team=[[13,26,65,2,.95],[4,100+t*2,30+t,5,.9]]) for t in range(7)])
        return dict(tracking=tr,review_players=[dict(role='LB',symbol=4,vpg_user_id=87)])

    def test_orientation(self):
        data=self.sample()
        p=_paths(data,0,6)[0]
        self.assertEqual((p['advance'],p['outward']),(6.2,-5.7))
        self.assertNotIn('relative',p)
        for f in data['tracking']['frames']:f['team'][0][1]=195
        self.assertEqual(_paths(data,0,6)[0]['advance'],-6.2)

    def test_no_credit_through_breaks(self):
        for kind in ('missing','different','doubt','ambiguous','tentative','keeper','jump'):
            data=self.sample()
            p=data['review_players'][0]
            rows=data['tracking']['frames']
            if kind=='missing':rows[-1]['team'].pop()
            if kind=='different':rows[2]['team'][1][3]=22
            if kind=='doubt':p.update(disputed=[dict(first=1,last=3)])
            if kind=='ambiguous':rows[0]['team'].append(rows[0]['team'][1])
            if kind=='tentative':p.update(tentative=True)
            if kind=='keeper':rows[1]['team'][0][1]=198
            if kind=='jump':rows[3]['team'][1][2]=100
            self.assertEqual(_paths(data,0,6),[],kind)

    def test_followup(self):
        data,d=fixture()
        s,segments,spans=observed(d)
        d['contacts'][4]='HOME'
        nxt=_next_control(d,segments,*spans)
        self.assertEqual(nxt['intervening'],[[4,'HOME']])
        self.assertEqual(nxt['delay_s'],.5)
        segments[5]=2
        self.assertIsNone(_next_control(d,segments,*spans))


@unittest.skipUnless((LAB/'sequence-audit.json').exists(),'Needs archived VPG screens')
class Screen(unittest.TestCase):
    def test_public_evidence(self):
        r=read('sequence-lineup-control.json')
        self.assertEqual([e['last'] for e in r['events'] if 'sequence' in e],[870,1321,3456])
        self.assertEqual(r['events'][5]['sequence']['gains']['vpg_user_id'],859189)
        self.assertFalse(any('sequence' in e for e in r['events'] if e['last'] in (3076,1027,487)))
        self.assertEqual(sum('response' in e for e in r['events']),10)
        self.assertTrue(all(p['role']!='CAM' for e in r['events'] for p in e.get('response',{}).get('paths',[])))

    def test_hidden_outlet_is_not_a_recovery(self):
        d=read('gpu-sequence/camera-control.json')
        l=read('sequence-acg-control.json')
        _,segments,spans=observed(d)
        for t in (1414,5072):
            e=next(e for e in l['events'] if e['last']==t)
            self.assertNotIn('sequence',e)
            self.assertEqual('outlet' in e,t==5072)
        e=deepcopy(e)
        del e['outlet']
        d['ball'][5083]=None
        annotate(d,segments,spans,[e])
        self.assertNotIn('outlet',e)



class Perspective(unittest.TestCase):
    def test_self_exclusion(self):
        from .pitch_projection import estimate,locations,fit_lens
        anchors=[(230,110,86,48),(650,170,128,54),(450,340,108,71),(760,370,139,74)]
        self.assertEqual(estimate(anchors,480,270), (111,64,0))
        self.assertIsNone(estimate(anchors[:3],480,270))
        self.assertIsNone(estimate(anchors,30,270))
        self.assertIsNone(estimate([(x,y,210-u,v) for x,y,u,v in anchors],480,270))
        self.assertIsNone(estimate([(x,200,u,v) for x,y,u,v in anchors],480,270))
        row=dict(team=[[i+4,u,v,1,.95] for i,(x,y,u,v) in enumerate(anchors)])
        paths=[dict(symbol=i+4,segment=i+1,reads=[[0,x,y,30,.9]],checked=True,
                    agreements=[[1,1,1.3],[2,1,1.1]]) for i,(x,y,_,_) in enumerate(anchors+[(480,270,111,64)])]
        p=dict(vpg_user_id=93,symbol=8,clips=[dict(kind='camera track',segment=5)])
        data=dict(tracking=dict(fps=6,frames=[row,dict(team=[[8,111,63,1,.95]])]),camera_tracks=paths,review_players=[p])
        self.assertIsNone(fit_lens(data))
        self.assertEqual(locations(data)[0]['point'],[111,64])
        self.assertEqual(locations(data)[0]['anchors'],[4,5,6,7])
        close=data['tracking']['frames'][1]['team'][0]
        close[3]=3
        self.assertFalse(locations(data))
        close[3]=1
        close[1]=142
        self.assertFalse(locations(data))
        close[1]=111
        row['team'].append([8,95,34,1,.95])
        self.assertFalse(locations(data))
        self.assertEqual(locations(data,True)[0]['point'],[111,64])
        row['team'].pop()
        p['tentative']=True
        self.assertFalse(locations(data))
        p['tentative']=False
        paths[-1]['checked']=False
        self.assertFalse(locations(data))
        paths[-1]['checked']=True
        row['team'].append([10,111,66,2,.97])
        self.assertFalse(locations(data))
        row['team'].pop()
        data['disputed_tracks']=[dict(symbol=8,first=0,last=0)]
        self.assertFalse(locations(data))

    @unittest.skipUnless((LAB/'projection-audit.json').exists(),'Requires VPG screen')
    def test_estimates_do_not_replace_sightings(self):
        audit=read('projection-audit.json')['screen']
        self.assertLess(audit['corrected_same_samples']['p95'],audit['flat_same_samples']['p95'])
        self.assertGreater(audit['all_later']['samples'],1000)
        players=read('sequence-lineup-players.json')['players']
        for p in players:
            observed={i for cell in p['zones']['cells'] for i in cell}
            for r in p.get('camera_locations',[]):
                self.assertNotIn(r['sample'],observed)
                self.assertNotIn(p['symbol'],r['anchors'])
                self.assertFalse(p.get('tentative'))
                self.assertEqual(r['vpg_user_id'],p['vpg_user_id'])
        self.assertEqual(audit['available'],sum(len(p.get('camera_locations',[])) for p in players))



class FullReview(unittest.TestCase):
    def test_bounce_before_contact(self):
        from .contact_context import bouncing_approach
        path=[[100,y] for y in (180,210,240,270,258,245)]
        self.assertTrue(bouncing_approach(path,[0]*6,5,36,6))
        self.assertFalse(bouncing_approach(path,[0,0,1,1,1,1],5,36,6))
        path[2]=None
        self.assertFalse(bouncing_approach(path,[0]*6,5,36,6))

    @unittest.skipUnless((LAB/'sequence-full-lineup-control.json').exists(),'Requires full worker run')
    def test_no_aerial_win_and_same_player_at_recovery(self):
        l=read('sequence-full-lineup-control.json')
        e=next(e for e in l['events'] if e['last']==1581)
        self.assertTrue(e['reason'])
        self.assertNotIn('sequence',e)
        e=next(e for e in l['events'] if e['last']==1320)
        self.assertEqual(e['sequence']['gains']['first_contact_check'],1320)
        self.assertEqual(e['sequence']['gains']['vpg_user_id'],859189)
        self.assertFalse(any(s['first']==1569 for s in l['spans']))
        d=read('sequence-worker/'+read('sequence-worker.json')['run_id']+'/camera-control.json')
        _,segments,spans=observed(d)
        example=deepcopy(e)
        del example['sequence']
        path=next(p for p in read('sequence-full-lineup-players.json')['camera_tracks']
                  if p['segment']==e['sequence']['gains']['track'])
        case=deepcopy(example)
        annotate(d,segments,l['spans'],[case],[path],[dict(symbol=14,first=1319,last=1320)])
        self.assertNotIn('gains',case['sequence'])
        path['contacts'].remove(1320)
        annotate(d,segments,l['spans'],[example],[path])
        self.assertNotIn('gains',example['sequence'])

