import unittest
from unittest.mock import patch

from .ball_path import rescue,select
from .contact_context import capture
from .control_ledger import build
from .test_control_ledger import fixture
from .player_evidence import add_controls


class PatchTests(unittest.TestCase):
    def test_added_contact_cannot_supply_required_support(self):
        data,d=fixture()
        d['supplemental']=[2,5]
        ledger=build(data,d)
        self.assertTrue(ledger['events'][0]['reason'])
        self.assertEqual(ledger['totals']['AWAY']['gains'],0)
        d['supplemental']=[1,2]
        self.assertTrue(build(data,d)['events'][0]['reason'])

    def test_strong_bracket_only(self):
        path=[[100,80,.92],None,[120,80,.88]]
        hit=[111,82,.6]
        trial=[[140,82,.98],hit,None]
        def run(live=(1,1,1),cuts=(),fps=6):
            return rescue(path,trial,fps,live,cuts)
        self.assertEqual(run(),[path[0],hit,path[2]])
        self.assertEqual(run(cuts={1}),path)
        self.assertEqual(run(cuts={2}),path)
        self.assertEqual(run(live=[1,0,1]),path)
        self.assertEqual(run(fps=2),path)
        trial[1]=[120,102,.9]
        self.assertEqual(run(),path)
        trial[1]=hit
        path[-1]=None
        self.assertEqual(run(),path)

    def test_no_radar_or_chained_rescue(self):
        a,b=[410,445,.9],[430,445,.9]
        self.assertEqual(rescue([a,None,b],[a,[420,445,.9],b],6,[1]*3,[]),[a,None,b])
        a,b=[410,100,.9],[450,100,.9]
        out=rescue([a,None,None,None,b],[a,[420,100,.9],[430,100,.9],[440,100,.9],b],6,[1]*5,[])
        self.assertEqual(out,[a,None,[430,100,.9],None,b])

    def test_paired_legacy_compatibility(self):
        rows=[[[80+i,95,.95]] for i in range(10)]
        before=select(rows,6,[1]*10)
        self.assertTrue(any(before))
        rows[3][0].append(.99)
        self.assertEqual(before,select(rows,6,[1]*10))

    def test_hud_mask(self):
        from .ball_hud import filter_peaks
        with patch('siege_ai_v2.ball_hud.plus_score',return_value=.85):
            self.assertEqual(filter_peaks(None,[[1,2,.5],[1,2,.12,.59],[2,3,.1]]),[[2,3,.1]])


class ContactTests(unittest.TestCase):
    def test_phase_zones_use_exact_samples(self):
        from .player_evidence import phase_zones
        player=dict(symbol=4,zones=dict(cells=[[0,1,2,4,5]]))
        tr=dict(side=1,start=10,fps=6,frames=[{}]*6)
        ledger=dict(start=10,fps=6,spans=[dict(team='AWAY',samples=[1,3]),
                                       dict(team='HOME',samples=[4,5])])
        points=[(i,1,2,20-i*6) for i in range(6)]
        with patch('siege_ai_v2.player_evidence.zone_samples',return_value={4:points}):
            phase_zones([player],ledger,tr)
            team=player['phase_zones']['team']
            other=player['phase_zones']['opponent']
            self.assertEqual(team['cells'][2],[1])
            self.assertEqual(team['ahead'],1)
            self.assertEqual(other['cells'][2],[4,5])
            self.assertEqual(other['level'],2)
            ledger['spans'][0]['samples'].append(4)
            with self.assertRaises(ValueError):phase_zones([player],ledger,tr)
            ledger['start']=9
            with self.assertRaises(ValueError):phase_zones([player],ledger,tr)

    def test_nearby(self):
        detail=dict(live=[True,False],contact_points=[[100,100,28],None],contacts=['HOME',None])
        side=['HOME',100,100,28]
        bodies=[[100,100,28,'HOME'],[106,100,29,'HOME'],[125,100,28,'AWAY'],
                [107,101,12,'AWAY'],[160,100,29,'AWAY']]
        self.assertEqual(capture([bodies,bodies],[[],[]],detail,lambda *a:side),[[0,1,side+[1]]])

    def contested(self):
        data,d=fixture()
        d['fps']=data['tracking']['fps']=5
        d['changes'][0].update(previous_s=.4,timestamp_s=1.,vod_s=11.,markers=[3,3],contacts=[3,3])
        d['ball'][3:5]=[None,None]
        d['context']=[[i,int(i==2),[side,50,100,30,0]] for i,side in enumerate(d['contacts']) if side]
        return data,d

    def test_contested_stays_uncredited(self):
        data,d=self.contested()
        r=build(data,d)
        e=r['events'][0]
        self.assertEqual(e['occluded_exchange']['gap_start'],3)
        self.assertEqual(e['occluded_exchange']['gap_end'],4)
        self.assertEqual(e['context']['nearby'],[2])
        self.assertTrue(e['reason'])
        self.assertEqual(r['totals']['AWAY']['gains'],0)
        self.assertNotIn('gains',e)
        self.assertEqual(r['samples']['missing'],2)
        person=dict(vpg_user_id=93,clips=[])
        add_controls([person],r)
        self.assertIn('0 of 3',person['clips'][0]['tags'][-1])

    def test_exclude_breaks_and_missing_context(self):
        for kind in ('cut','dead','distant','missing','conflict','legacy','jump'):
            data,d=self.contested()
            if kind=='cut':d['cuts']=[4]
            if kind=='dead':d['live'][3]=False
            if kind=='legacy':d.pop('context')
            if kind=='distant':d['context'][2][1]=0
            if kind=='missing':d['context']=d['context'][:3]
            if kind=='conflict':
                for p in d['context']:p[2][0]='HOME'
            if kind=='jump':d['ball'][5][0]+=500
            self.assertNotIn('occluded_exchange',build(data,d)['events'][0],kind)

