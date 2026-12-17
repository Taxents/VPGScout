import json
from copy import deepcopy
from unittest import TestCase,skipUnless
import numpy as np
from .lobby_scroll import final_stroke
from .lobby import resolve
from .kickoff_proof import verify
from .player_evidence import timeline
from .control_ledger import build
from .test_control_ledger import fixture
from .baseline import LAB
from .ball_data import read


class LobbyGlyph(TestCase):
    def test_terminal_glyph(self):
        image=np.zeros((18,60),np.uint8)
        image[5:14,10:21]=180
        image[5:14,42:44]=175
        self.assertEqual(final_stroke(image),'straight')
        image[6,41]=180
        self.assertEqual(final_stroke(image),'one')
        image[9,41]=192
        self.assertIsNone(final_stroke(image))
        self.assertIsNone(final_stroke(image[:,:45]))
        self.assertIsNone(final_stroke(image[:,:23]))
        self.assertIsNone(final_stroke(0*image))

    def cards(self):
        names=['athenal','goalpost1','bernice','champion','jubilee','cobalt','orange',
               'eclipse','viridian','athletic','umbra']
        players=[dict(uid=i+1,name=name,side=1) for i,name in enumerate(names)]
        cards=[dict(role=str(i),tag=name,x=1,y=2,quality=.97,stitched=True) for i,name in enumerate(names)]
        cards[0].update(tag='athena1',stroke='straight')
        cards[1]['stroke']='one'
        return [(t,deepcopy(cards)) for t in (8,12,16)],players

    def test_visual_candidate_is_not_exact(self):
        cards,players=self.cards()
        s=resolve(cards,players)['slots'][0]
        self.assertIsNone(s['uid'])
        self.assertEqual(s['exact_reads'],0)
        self.assertEqual(s['visual_candidate']['uid'],1)
        self.assertEqual(s['visual_candidate']['times'],[8,12,16])

    def test_reject_weak_evidence(self):
        for kind in ('confusable','late','same','few','font','shoulder','unstitched','fraction','alias'):
            cards,players=self.cards()
            handles=None
            if kind=='confusable':players.append(dict(side=0,name='athenaI',uid=20))
            if kind=='late':cards[-1][1][0]['tag']='other'
            if kind=='same':cards[2]=(12.2,cards[2][1])
            if kind=='few':cards.pop()
            if kind=='font':cards[-1][1][1]['stroke']=None
            if kind=='shoulder':cards[-1][1][0]['stroke']='one'
            if kind=='unstitched':cards[-1][1][0].pop('stitched')
            if kind=='fraction':cards[-1][1][0]['quality']=.45
            if kind=='alias':handles={1:dict(psn='athena1')}
            s=resolve(cards,players,handles)['slots'][0]
            self.assertNotIn('visual_candidate',s,kind)

    def test_stop_at_position_checks(self):
        from .camera_tracks import disputed
        paths=[dict(symbol=4,conflicts=[[3,1,25],[4,1,30],[7,2,17]],agreements=[[1,1,3],[6,1,4]])]
        tr=dict(frames=[dict(team=[[4,10,20,1 if i<=6 else 2,.99]]) for i in range(10)])
        self.assertEqual(disputed(paths,tr),[dict(symbol=4,segment=1,first=2,last=5,conflicts=[3,4])])
        data,d=fixture()
        data['disputed_tracks']=[dict(symbol=4,first=4,last=5)]
        self.assertNotIn('gains',build(data,d)['events'][0])

    def test_no_actor_credit(self):
        data,d=fixture()
        data['review_players'][0]['tentative']=True
        output=build(data,d)
        self.assertNotIn('vpg_user_id',output['events'][0]['gains'])
        self.assertEqual(output['totals']['AWAY']['anonymous_gains'],1)


@skipUnless((LAB/'identity-screen.json').exists(),'real Siege queue test')
class OpeningProof(TestCase):
    @classmethod
    def setUpClass(cls):
        folder=read('identity-screen.json')['folder']
        raw=(LAB/folder/'lineup.html').read_text(encoding='utf8')
        cls.data=json.JSONDecoder().raw_decode(raw.split('const data=',1)[1])[0]
        cls.detail=read(folder+'/camera-control.json')

    def test_disputed_markers(self):
        from .camera_tracks import disputed
        tr=self.data['tracking']
        paths=self.data['camera_tracks']
        held=disputed(paths,tr)
        self.assertEqual(held,self.data['disputed_tracks'])
        self.assertEqual({i for w in held for i in w['conflicts']},{504,505,3262})
        for window in held:
            player=next(p for p in self.data['review_players'] if p['symbol']==window['symbol'])
            times=set(range(window['first'],window['last']+1))
            self.assertFalse(times.intersection(i for cell in player['zones']['cells'] for i in cell))
            self.assertTrue(all(c['last']<window['first'] or c['first']>window['last'] for c in player['clips']))
            self.assertFalse(any(times.intersection(z['samples']) and
                z.get('marker',{}).get('symbol')==window['symbol'] for z in self.data['control']['spans']))

    def test_real_colour(self):
        d=self.data
        checks=verify(d['tracking'],d['camera_tracks'],self.detail,[])
        self.assertEqual(len(checks),1)
        self.assertEqual(checks[0]['symbol'],14)
        self.assertGreaterEqual(checks[0]['anchors'],5)
        self.assertEqual(checks[0]['returns'],[116,117,118])
        self.assertEqual(timeline(d)['players'],d['review_players'])
        self.assertEqual(len(timeline(dict(d,kickoff_checks=[]))['players']),10)
        self.assertFalse(timeline(dict(d,lobby=None))['players'])

    def test_no_invented_opening(self):
        for kind in ('hidden','cut','different layout','weak','duplicate','no body','no anchors',
                     'no ball','no return','wrong team','boost','competing'):
            paths=self.data['camera_tracks']
            tr=dict(self.data['tracking'])
            tr['frames']=deepcopy(tr['frames'][:142])
            d=dict(self.detail)
            cuts=[]
            if kind=='hidden':d['live']=[i!=113 for i in range(142)]
            if kind=='cut':cuts=[115]
            if kind=='different layout':tr['opening_mode']='triangles'
            if kind=='weak':tr['weak_reveals']=[[14,109,142,50,.6]]
            if kind=='duplicate':tr['slots']=tr['slots']+[next(s for s in tr['slots'] if s.get('symbol')==14)]
            if kind=='no body':paths=[]
            if kind=='no anchors':d['body_marks']=[]
            if kind=='no ball':tr['frames'][111]['ball']=None
            if kind=='no return':
                for f in tr['frames'][112:]:f['team']=[]
            if kind=='wrong team':d['contacts']=['HOME']*142
            if kind=='boost':d['supplemental']=[111]
            if kind=='competing':tr['frames'][111]['team'].append([14,94,63,2,.95])
            self.assertEqual(verify(tr,paths,d,cuts),[],kind)

