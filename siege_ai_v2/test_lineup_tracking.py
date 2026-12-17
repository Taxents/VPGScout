"""Regression coverage for lobby-first identity and radar review isolation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,skipUnless
from unittest.mock import patch
import numpy as np
from .baseline import LAB
from .classic_radar import Scanner,LABELS,WEIGHTS
from .lobby import resolve,match_slot,positions
from .lineup_tracking import make_report,kickoff,symbol_tracks,opponent_tracks,vpg_slots,role_candidates
from .lineup_report import write_report


class LobbyTests(TestCase):
    def setUp(self):
        self.p=[dict(name=n,side=1,uid=i+1,role='CAM') for i,n in enumerate(['SignalGreen','Alpha61','PlayerSeven'])]
        self.cards=[dict(role=r,x=0,y=0,tag=p['name']) for r,p in zip(['ST','CAM','GK'],self.p)]

    def test_duplicates(self):
        lobby=resolve([(10,self.cards),(10,self.cards)],self.p)
        self.assertTrue(all(s['uid'] is None for s in lobby['slots']))
        self.assertIsNone(resolve([(10,self.cards[:2])],self.p))

    def test_exact_v_partial(self):
        self.cards[0]['tag']='SignalGr'
        lobby=resolve([(10,self.cards),(12,self.cards)],self.p)
        # Unique 4+ char scrolling fragment across >=2 independent windows is accepted as partial_unique
        self.assertEqual([s['uid'] for s in lobby['slots']],[1,2,3])
        self.assertEqual(lobby['slots'][0]['match_mode'],'partial_unique')
        self.assertEqual(lobby['slots'][1]['match_mode'],'exact')
        self.assertEqual(lobby['slots'][0]['suggestion'],1)
        # If full exact scroll is also seen, exact overrides partial
        full_cards=[dict(self.cards[0],tag='SignalGreen')]+self.cards[1:]
        lobby_full=resolve([(10,self.cards),(12,full_cards),(15,full_cards)],self.p)
        self.assertEqual(lobby_full['slots'][0]['uid'],1)
        self.assertEqual(lobby_full['slots'][0]['match_mode'],'exact')

    def test_unrelated_or_ambiguous(self):
        self.assertIsNone(match_slot('SignalGreen',self.p+[dict(name='SignalGreen1',uid=4)]))
        self.p[0]['side']=0
        self.assertIsNone(resolve([(1,self.cards)],self.p))
        self.assertEqual(positions(np.zeros((540,960,3),np.uint8)),[])

    def test_no_role_guess(self):
        self.assertEqual([x['suggestion'] for x in vpg_slots(self.p,1)],[None]*3)
        self.assertFalse(any(s.get('role_hint') for s in vpg_slots(self.p,1)))

    def test_roster_without_ea_ids(self):
        self.p[0]['role']='GK'
        self.p[1]['role']='ST'
        self.p[2]['side']=0
        slots=vpg_slots(self.p,1)
        self.assertEqual([s['role_hint'] for s in slots],[1,2])
        self.assertTrue(all(s['uid'] is None and not s['tags'] for s in slots))
        existing=[dict(role='RM',suggestion=2),dict(role='ST'),dict(role='CAM')]
        self.assertEqual(role_candidates(existing,self.p,1),existing)


class TrackingTests(TestCase):
    def test_turnover_windows_keep_only_continuous_paths(self):
        from .movement import transition_evidence
        slots=[dict(symbol=k,role=str(k)) for k in range(4,9)]
        frames=[dict(team=[[k,20+k*10+i,40,1,.95] for k in range(4,9)]) for i in range(13)]
        tr=dict(side=0,frames=frames,fps=6,slots=slots)
        events=[dict(timestamp_s=1)]
        paths=transition_evidence(tr,events,[])[0]['paths']
        self.assertEqual(len(paths),5)
        self.assertNotIn('after',paths[0])
        self.assertFalse(transition_evidence(tr,events,[5]))
        self.assertFalse(transition_evidence(tr,events+[dict(timestamp_s=1.5)],[]))
        frames[6]['team'][0][3]=2
        self.assertEqual(len(transition_evidence(tr,events,[])[0]['paths']),4)
        frames[4]['team'][1][1]+=40
        self.assertFalse(transition_evidence(tr,events,[]))

    def test_motion_direction_and_team_contact(self):
        from .movement import movement_windows,describe
        frames=[dict(team=[[4,60+2*i,50,1,.95],[9,17,63,1,.97]]+
                     [[k,100+i,20+k*5,1,.95] for k in range(5,9)]) for i in range(13)]
        tr=dict(side=1,frames=frames,slots=[dict(symbol=9,role='GK',margin=8,clear=3)],
                movement=movement_windows(frames,6,[4]))
        w=tr['movement'][0]
        describe(tr,['AWAY']*4+[None]*9)
        self.assertEqual(w['context']['advance'],12.4)
        self.assertIn('Team contact',w['context']['tags'])
        self.assertIn('Forward',w['context']['tags'])
        for row in frames:row['team'][1][1]=200
        describe(tr,['HOME']*13)
        self.assertEqual(w['context']['advance'],-12.4)
        self.assertIn('Opponent contact',w['context']['tags'])
        self.assertIn('Drop',w['context']['tags'])
        frames[1]['team'][1][1]=16
        describe(tr,['AWAY']*12+['HOME'])
        self.assertNotIn('advance',w['context'])
        self.assertNotIn('contact',w['context'])
        frames[1]['team'][1][1]=200
        frames[1]['team'][1][3]=3
        describe(tr)
        self.assertNotIn('advance',w['context'])
        with self.assertRaises(ValueError):describe(tr,[])

    def test_motion_needs_continuity_and_context(self):
        from .movement import movement_windows
        frames=[dict(team=[[4,60+2*i,50,1,.95]]+
                     [[k,100+i,20+k*5,1,.95] for k in range(5,9)]) for i in range(13)]
        result=movement_windows(frames,6,[4])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['length_pct'],12.4)
        self.assertEqual(result[0]['team_length_pct'],6.2)
        self.assertFalse(movement_windows(frames,6,[4],cuts=[7]))
        frames[5]['team'][0][3]=2
        self.assertFalse(movement_windows(frames,6,[4]))
        frames[5]['team']=[]
        self.assertFalse(movement_windows(frames,6,[4]))

    def test_cut_starts_fresh_segments(self):
        row=[[20+12*j,50,j,.98] for j in range(4,11)]
        row+=[[x,30,1,.95] for x in [20,30,40,50,60]]
        team=symbol_tracks([row]*8,6,cuts=[4])
        opp=opponent_tracks([row]*8,6,cuts=[4])
        self.assertNotEqual(team[3][4][2],team[4][4][2])
        self.assertTrue(opp[3] and opp[4])
        self.assertFalse({p[2] for p in opp[3]} & {p[2] for p in opp[4]})

    def test_no_signal(self):
        self.assertIsNone(kickoff([[[100,50,3,.99]]]*20))
        self.assertIsNone(make_report([[]],6,None,[],0))
        self.assertEqual(symbol_tracks([[]],6),[{}])

    def test_ambiguity_and_cut(self):
        row=[[20+12*j,50,j,.98] for j in range(4,11)]
        other=row+[[70,50,4,.98]]
        tracks=symbol_tracks([row]*4+[other]+[[]]*8+[row]*4,6)
        self.assertNotIn(4,tracks[4])
        self.assertNotEqual(tracks[0][4][2],tracks[-1][4][2])
        self.assertEqual(tracks[9],{})

    def test_anonymous(self):
        row=[[x,30,1,.95] for x in [20,30,40,50,60]]
        tracks=opponent_tracks([row]*3+[[]]*6+[row]*3,6)
        self.assertEqual(len(tracks[0]),5)
        self.assertFalse(set(t[2] for t in tracks[0])&set(t[2] for t in tracks[-1]))

    def test_mask_breaks_even_a_single_frame(self):
        live=[True]*4+[False]+[True]*4
        row=[[20+12*j,50,j,.98] for j in range(4,11)]
        row+=[[x,30,1,.95] for x in [20,30,40,50,60]]
        team=symbol_tracks([row]*9,6,live=live)
        opp=opponent_tracks([row]*9,6,live)
        self.assertFalse(team[4] or opp[4])
        self.assertNotEqual(team[3][4][2],team[5][4][2])
        self.assertFalse({p[2] for p in opp[3]} & {p[2] for p in opp[5]})

    @skipUnless((LAB/'symbols-opening-1658000.json').exists(),'public kickoff excerpts')
    def test_alternate_openings(self):
        for mid in (1658000,1665009):
            info=json.loads((LAB/f'opening-{mid}.json').read_text())
            sample=json.loads((LAB/f'symbols-opening-{mid}.json').read_text())
            rows=[r if ok else [] for r,ok in zip(sample['rows'],sample['live'])]
            rep=make_report(rows,6,info['lobby'],info['players'],sample['start'])
            if mid==1665009:
                self.assertIsNone(rep)
                self.assertNotIn(859189,[p['uid'] for p in info['players']])
                self.assertNotIn(859189,[s['uid'] for s in info['lobby']['slots']])
                continue
            self.assertEqual(rep['opening_mode'],'colour')
            self.assertIn('orange',rep['excluded'])
            self.assertGreaterEqual(sum('symbol' in s for s in rep['slots']),6)
            self.assertTrue(all(LABELS[s['symbol']] not in rep['excluded'] for s in rep['slots'] if 'symbol' in s))
            self.assertFalse(any(LABELS[x[0]] in rep['excluded'] for f in rep['frames'] for x in f['team']))
            self.assertIsNone(make_report(rows[:96],6,info['lobby'],info['players'],sample['start']))

    def test_unsupported_layout(self):
        with patch('siege_ai_v2.classic_radar.load',return_value=object()),patch(
            'siege_ai_v2.classic_radar.detect',side_effect=lambda m,b:[[]]*len(b)):
            s=Scanner(1,'cpu')
            for _ in range(200):s.append(np.zeros((72,128,3),np.uint8))
            self.assertFalse(s.enabled)
            self.assertEqual(s.finish()['rows'],[])

    def test_failure_isolation(self):
        with patch('siege_ai_v2.classic_radar.load',side_effect=RuntimeError('test')):
            s=Scanner(6,'cpu')
            s.enabled=True
            s.append(np.zeros((72,128,3),np.uint8))
            self.assertEqual(s.finish(),dict(rows=[],error='RuntimeError'))

    def test_manifest(self):
        with TemporaryDirectory() as d:
            folder=Path(d)
            write_report(folder,222,['A</script>','B'],[],None,dict(rows=[]),6,0,'https://unrelated.invalid')
            body=(folder/'lineup.html').read_text(encoding='utf8')
            self.assertNotIn('A</script>',body)
            self.assertNotIn('unrelated.invalid',body)
            self.assertIn('unsupported opening',body)
            with self.assertRaises(ValueError):
                write_report(folder,1,['A','B'],[],None,dict(rows=[[]]),6,0,'',[])

    @skipUnless((LAB/'symbols-1658021.json').exists(),'real Twitch sample')
    def test_real_kickoff(self):
        info=json.loads((LAB/'lobby-1658021.json').read_text())
        rows=json.loads((LAB/'symbols-1658021.json').read_text())['rows'][:140]
        rep=make_report(rows,6,info['lobby'],info['players'],4986)
        self.assertEqual(rep['side'],1)
        self.assertEqual(len(set(x['symbol'] for x in rep['slots'])),11)
        self.assertEqual(sum('uid' in s and s['uid'] is not None for s in rep['slots']),3)
        self.assertIsNone(make_report(rows,6,dict(info['lobby'],side=0),info['players'],4986))
        self.assertEqual(rep['status'],'review only')
        self.assertTrue(all(len(f['team'])<=11 for f in rep['frames']))
        self.assertEqual(next(x for x in rep['slots'] if x['role']=='RDM')['uid'],859189)
        self.assertEqual([s['role'] for s in rep['slots'] if s.get('role_hint')],['ST','RB'])
        self.assertEqual({s['role'] for s in rep['triangles'] if s.get('role_hint')},{'LM','RM','CDM','GK'})
        self.assertTrue(all(s['uid'] is None for s in rep['triangles']))
        self.assertEqual(len(set(x['track'] for x in rep['triangles'])),11)
        replay=make_report(rows+[[]]*15+rows,6,None,info['players'],4986)
        self.assertEqual(sum(bool(x.get('role_hint')) for x in replay['slots']),4)
        self.assertTrue(all(x['uid'] is None for x in replay['slots']))
        first={x['track'] for x in replay['triangles']}
        self.assertFalse(any(t[2] in first for fr in replay['frames'][155:] for t in fr['other']))
        self.assertTrue(WEIGHTS.is_file())

