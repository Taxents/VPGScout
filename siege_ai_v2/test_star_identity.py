import unittest
import numpy as np
from .star_identity import identify,sightings,matches_at_frames


class Selected(unittest.TestCase):
    def setUp(self):
        self.players=[dict(uid=i+1,name='Player'+str(i),side=i//11) for i in range(22)]
        self.players[0]['name']='SC9'
        self.slot=dict(uid=1,role='RCM',exact_reads=2,exact_times=[22,24])
        self.card=dict(side=0,slots=[self.slot]+[{} for _ in range(10)])
        self.hud=[(i,'6 SC9',.8) for i in range(0,301,60)]

    def check(self):
        return identify(self.players,self.card,self.hud,40)

    def test_exact(self):
        result=self.check()
        self.assertEqual((result['uid'],result['role'],result['number']),(1,'RCM',6))

    def test_same_name_or_number_collision(self):
        for name in ('S-C9','SC9'):
            self.players[15]['name']=name
            self.assertIsNone(self.check())
        self.players[15]['name']='SC9'
        self.players[0]['name']='7SC9'
        self.hud=[(i,'67SC9',q) for i,_,q in self.hud]
        self.assertIsNone(self.check())

    def test_contradictions(self):
        for text in ('6Player2','7SC9','8Other'):
            self.hud.extend([(320,text,.85),(380,text,.85)])
            self.assertIsNone(self.check())
            del self.hud[-2:]
        self.card['side']=1
        self.assertIsNone(self.check())

    def test_weak_evidence(self):
        for change in (dict(exact_reads=1),dict(exact_times=[21,21]),dict(role='ANY'),
                       dict(exact_times=[40,41]),dict(uid=None),dict(conflict=True)):
            self.card['slots'][0]=dict(self.slot,**change)
            self.assertIsNone(self.check())
        self.card['slots'][0]=self.slot
        self.hud=[self.hud[0]]*10
        self.assertIsNone(self.check())

    def scene(self):
        points=[(300,190),(630,190),(300,350),(630,350),(480,270)]
        a=[[k,.8,x,y,32,x,y-50,55 if k==8 else 0] for k,(x,y) in enumerate(points,4)]
        b=np.array([[round(x*.1+50),round(y*.1+30),202,0,0,0,k,220] for k,(x,y) in enumerate(points,4)])
        f=[[[x,y,j,202] for j,(x,y) in enumerate(b[:,:2].tolist())],[]]
        return [a]*120,[b]*120,[f]*120

    def test_leave_one_out(self):
        a,b,f=self.scene()
        hits=sightings(self.check(),a,b,f)
        self.assertFalse(hits['analysis_eligible'])
        self.assertEqual(hits['sightings'][0]['anchors'],4)
        b[0][-1,0]+=10
        f[0][0][-1][0]+=10
        self.assertIsNone(sightings(self.check(),a,b,f))

    def test_reject_ambiguous_interpolated_or_missing(self):
        for kind in ('multiple','fill','few','duplicate','switch','weak'):
            a,b,f=self.scene()
            if kind=='multiple':f[0][0].append([99,57,9,211])
            if kind=='fill':f[0][0][-1][-1]=0
            if kind=='few':a[0].pop(0)
            if kind=='duplicate':a[0][0][-1]=50
            if kind=='switch':a[-12:]=[[[5,.8,480,270,32,480,220,55]]]*12
            if kind=='weak':b[0][-1,7]=100
            self.assertIsNone(sightings(self.check(),a,b,f),kind)

    def test_hud_expires(self):
        a,b,f=self.scene()
        _,hits=matches_at_frames(dict(hud=[24]),a,b,f)
        self.assertEqual(hits[-1]['i'],60)

