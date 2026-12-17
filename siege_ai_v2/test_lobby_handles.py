"""Fixture-scoped gaming handles, independent OCR votes, and review-only track evidence."""
import json,sqlite3
from unittest import TestCase,skipUnless
from unittest.mock import Mock
import numpy as np
from .baseline import LAB
from .ball_data import read
from .vpg_handles import lookup,install,cache_profile
from .lobby import match_slot,resolve,later_cards
from .lobby_scroll import stitch
from .lineup_tracking import make_report,role_candidates
from .player_evidence import zone_samples,distribution,timeline
from .triangle_radar import clean


class Profiles(TestCase):
    def setUp(self):
        self.conn=sqlite3.connect(':memory:')
        self.addCleanup(self.conn.close)
        install(self.conn)
        self.p=[dict(uid=i+1,name=n,side=1) for i,n in enumerate(['Some One','Another','Third','Fourth'])]
        self.raw=dict(id=1,username='Some One',psn='other_handle',email='private',bio='sensitive',
                      xbox='not set',origin='https://invalid.local/')

    def test_strict_gaming_fields_and_expiry(self):
        get=Mock(return_value=self.raw)
        for _ in range(2):
            self.assertEqual(lookup(self.conn,self.p[:1],get),{1:{'psn':'other_handle'}})
        get.assert_called_once_with('users/Some%20One/',timeout=3)
        row=self.conn.execute('SELECT * FROM vod_gaming_handles').fetchone()
        self.assertEqual(row[2:5],(None,'other_handle',None))
        self.assertNotIn('private',str(row))
        with self.conn:self.conn.execute("UPDATE vod_gaming_handles SET checked_utc='2001-01-01'")
        self.assertEqual(lookup(self.conn,self.p[:1],Mock(return_value=None)),{})
        self.assertEqual(lookup(self.conn,self.p[:1],get),{1:{'psn':'other_handle'}})
        self.assertEqual(get.call_count,2)

    def test_wrong_uid_and_renamed_user(self):
        for profile in (dict(self.raw,id=2),dict(self.raw,username='different'),None,{}):
            self.assertIsNone(cache_profile(self.conn,1,'Some One',profile))
        self.assertEqual(self.conn.execute('SELECT count(*) FROM vod_gaming_handles').fetchone()[0],0)

    def test_outage_and_cancellation(self):
        get=Mock(return_value=None)
        self.assertEqual(lookup(self.conn,self.p,get),{})
        self.assertEqual(get.call_count,2)
        with self.assertRaises(InterruptedError):
            lookup(self.conn,self.p,get,Mock(side_effect=InterruptedError()))
        self.assertEqual(get.call_count,2)
        with self.conn:
            self.conn.execute('BEGIN IMMEDIATE')
            with self.assertRaises(RuntimeError):lookup(self.conn,self.p,get)

    def test_duplicate_handle(self):
        h={1:dict(psn='blue_fire'),2:dict(origin='BlueFire')}
        self.assertIsNone(match_slot('BLUE_FIRE',self.p,h))
        self.assertEqual(match_slot('blue_fire',self.p,{1:h[1]}),1)

    def test_independent_windows(self):
        cards=[dict(role=r,x=0,y=0,tag=n) for r,n in zip(
            ('LM','GK','RDM','ST'),('blue_fire','Another','Third','Fourth'))]
        h={1:dict(psn='blue_fire',origin='other')}
        for second in (dict(cards[0],tag='bluefire'),dict(cards[0],tag='other'),
                       dict(cards[0],quality=.5)):
            self.assertIsNone(resolve([(1,cards),(4,[second]+cards[1:])],self.p,h)['slots'][0]['uid'])
        for t in (1,1.5,2.9):
            self.assertIsNone(resolve([(1,cards),(t,cards)],self.p,h)['slots'][0]['uid'])
        result=resolve([(1,cards),(3,cards)],self.p,h)['slots'][0]
        self.assertEqual((result['uid'],result['handle_source'],result['exact_times']),(1,'psn',[1,3]))
        with self.assertRaises(ValueError):resolve([(1,cards)],self.p+self.p[:1])

    def test_late_change(self):
        first=[dict(role=r,x=i,y=0,tag=p['name']) for i,(r,p) in enumerate(zip(['LM','ST','GK','RM'],self.p))]
        later=[dict(s) for s in first]
        later[0]['tag']='different'
        joined=later_cards([(2,first),(6,first)],[(25,later),(27,later)])
        out=resolve(joined,self.p+[dict(uid=5,name='different',side=1)])
        self.assertIsNone(out['slots'][0]['uid'])
        self.assertTrue(out['slots'][0]['conflict'])
        self.assertNotIn('role_hint',role_candidates(out['slots'],[dict(role='LM',side=1,uid=1)],1)[0])
        later[0]['role']='LWB'
        self.assertEqual(later_cards([(2,first)],[(22,later)]),[(22,later)])

    def test_moving_text(self):
        ref=np.random.default_rng(42).integers(0,255,(18,81),dtype=np.uint8)
        images=[ref[:,i:i+60].astype(np.float32) for i in [0,5,11,15,21,15,10,5]]
        np.testing.assert_array_equal(stitch(images),ref)
        self.assertIsNone(stitch([np.zeros((18,60),np.float32)]*8))


class Evidence(TestCase):
    def test_zones_flip_both_axes_and_reject_missing_keeper(self):
        tr=dict(slots=[dict(role='GK',symbol=13,margin=14,clear=3)],fps=6,frames=[])
        for sign in [1,-1]:
            for _ in range(6):
                team=[[13,18 if sign==1 else 204,62,1,.97],[9,180 if sign==1 else 42,20 if sign==1 else 108,1,.93]]
                team.extend([[k,40,30,1,.97] for k in (4,5,6)])
                tr['frames'].append(dict(team=team,ball=[100,58]))
        tr['frames'][0]['team'].pop(0)
        tr['frames'][1]['team'][1][4]=.56
        tr['frames'][2]['ball']=None
        z=distribution(zone_samples(tr)[9],{1})
        self.assertEqual(z['total'],10)
        self.assertEqual(z['ahead'],9)
        self.assertEqual(len(z['cells'][2]),10)
        tr['slots'][0]['clear']=1
        self.assertFalse(zone_samples(tr))

    def test_layout_stripes(self):
        line=[[j,20,10,.98] for j in range(25,150,6)]
        self.assertEqual(clean(line+[[40,60,10,.9]]),[[40,60,10,.9]])

    @skipUnless((LAB/'layout-checks.json').exists(),'public samples')
    def test_three_lobbies(self):
        for mid in (1665009,1658000,1658021):
            info=read(f'handles-{mid}.json')
            cards=info['lobby']['slots']
            self.assertEqual(len({s['uid'] for s in cards if s['uid']}),10)
            rdm=next(s for s in cards if s['role']=='RDM')
            self.assertEqual(rdm['uid'],855527 if mid==1665009 else 859189)
            self.assertTrue(all(s['exact_times'][-1]-s['exact_times'][0]>=2 for s in cards if s['uid']))
            self.assertIsNone(next(s for s in cards if s['role']=='CAM')['uid'])
            if mid==1658000:
                lm=next(s for s in cards if s['role']=='LM')
                self.assertTrue(min(lm['exact_times'])>info['offset']-48)

    @skipUnless((LAB/'layout-1665009'/'detections.json').exists(),'alternate layout')
    def test_alternate_requires_visible_side_and_rejects_credit(self):
        folder=LAB/'layout-1665009'
        data=json.loads((folder/'detections.json').read_text())
        info=read('handles-1665009.json')
        def check(lobby):
            return make_report(data['symbols']['rows'],6,lobby,info['players'],data['offset'],
                              data['live'],data['cuts'],'triangles')
        self.assertIsNone(check(None))
        self.assertIsNone(check(dict(info['lobby'],side=1)))
        tr=check(info['lobby'])
        self.assertEqual(tr['opening_mode'],'triangles')
        self.assertGreaterEqual(sum('symbol' in s for s in tr['slots']),4)
        self.assertFalse(json.loads((folder/'lineup-players.json').read_text())['players'])

    @skipUnless((LAB/'live-lineup-players.json').exists(),'full-length development sample')
    def test_player_timelines(self):
        html=(LAB/'live-lineup.html').read_text(encoding='utf8')
        data=json.JSONDecoder().raw_decode(html.split('const data=',1)[1])[0]
        result=timeline(data)
        self.assertEqual(result,read('live-lineup-players.json'))
        self.assertEqual(len(result['players']),9)
        for p in result['players']:
            self.assertNotIn(p['role'],('RDM','CAM'))
            self.assertLessEqual(p['zones']['total'],p['observations'])
            self.assertTrue(p['times'])
            for clip in p['clips']:
                self.assertAlmostEqual(clip['vod_s'],4970+clip['first']/6,places=3)
                if clip['kind']=='possible touch':self.assertEqual(clip['tags'],['Visible'])
        data['players'][0]['uid']=data['players'][1]['uid']
        with self.assertRaises(ValueError):timeline(data)

