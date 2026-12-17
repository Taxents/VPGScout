from copy import deepcopy
from unittest import TestCase
from .anonymous_runs import build,directions,observations,vote


def stream():
    frames=[]
    for i in range(7):
        a=[[20,64,0,240],[115+2*i,50,1,240]]+[[60,20+10*j,2+j,230] for j in range(6)]
        b=[[200,64,0,240],[115+2*i,55,1,240]]+[[165,25+10*j,2+j,230] for j in range(6)]
        frames.append([a,b])
    return dict(analysis_eligible=False,frames=frames,fps=6,layout='triangles',ball=[None]*7,start=0,match_id=123)


class AnonymousRuns(TestCase):
    def setUp(self):
        self.s=stream()

    def test_symmetric_shapes_and_unlinked_participants(self):
        before=deepcopy(self.s)
        clip,=build(self.s,[])['clips']
        self.assertEqual(self.s,before)
        self.assertEqual(clip['kind'],'Stayed with runner')
        self.assertEqual((clip['side'],clip['direction']),(0,1))
        self.assertFalse(any(k.endswith('_uid') for k in clip))
        self.assertNotIn('team',clip)
        for fr in self.s['frames']:fr.reverse()
        self.s['layout']='discs'
        other,=build(self.s,[])['clips']
        self.assertEqual(other,dict(clip,side=1))
        for fr in self.s['frames']:
            for group in fr:
                for p in group:p[0]=222-p[0]
        mirrored,=build(self.s,[])['clips']
        self.assertEqual(mirrored['direction'],-1)
        self.assertEqual(mirrored['advance_m'],clip['advance_m'])

    def test_no_direction_across_reversal(self):
        first=observations(self.s['frames'][0])
        second=list(reversed(first))
        self.assertEqual(vote(first),0)
        self.assertEqual(vote(second),1)
        self.assertEqual(directions([first]*7+[second]*7,[]),[None]*14)
        self.assertEqual(directions([first]*7+[second]*7,[7]),[0]*7+[1]*7)
        self.assertEqual(directions([first]*3+[None]+[second]*7,[]),[None]*4+[1]*7)
        self.assertEqual(directions([first]*3,[]),[None]*3)
        self.assertFalse(build(self.s,[3])['clips'])

    def test_no_estimates_or_competing_bodies(self):
        group=self.s['frames'][3][1]
        group.append([122,52,9,175])
        self.assertFalse(build(self.s,[])['clips'])
        group.pop()
        group[1][-1]=0
        self.assertFalse(build(self.s,[])['clips'])
        group[1][-1]=240
        group[1][2]=group[0][2]
        self.assertFalse(build(self.s,[])['clips'])

    def test_account_for_opponent_retreat(self):
        for i,fr in enumerate(self.s['frames']):
            fr[0][1][0]=115+1.5*i
            fr[1][1][:2]=[122+3*i,50]
        clip,=build(self.s,[])['clips']
        self.assertEqual(clip['kind'],'Opponent opened gap')
        self.assertGreater(clip['runner_closing_m'],0)
        self.assertLess(clip['defender_closing_m'],0)

    def test_runner_and_shared_separation(self):
        for i,fr in enumerate(self.s['frames']):fr[1][1][:2]=[110,50]
        clip,=build(self.s,[])['clips']
        self.assertEqual(clip['kind'],'Runner opened gap')
        for i,fr in enumerate(self.s['frames']):fr[1][1][:2]=[110-2*i,50]
        clips=build(self.s,[])['clips']
        self.assertEqual({w['side'] for w in clips},{0,1})
        self.assertTrue(all(w['kind']=='Both moved apart' for w in clips))

    def test_invalid_source(self):
        for key,bad in [('layout','unknown'),('analysis_eligible',True),('fps',12),('ball',[])]:
            with self.assertRaises(ValueError):build(dict(self.s,**{key:bad}),[])

