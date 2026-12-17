import unittest
import numpy as np
from .peer_motion import register,supplement,stable_edges


class PeerMotion(unittest.TestCase):
    def setUp(self):
        self.live=[True]*38
        self.peer={}
        self.raw=[]
        self.solo=dict(frames=[[[],[]] for i in self.live])
        for i in range(len(self.live)):
            row=np.zeros((1,13),dtype=np.uint8)
            row[0,:3]=[30+2*i,50,195]
            self.raw.append(row)
            self.peer[i]=[[(30+2*i,50,230)],[]]

    def read(self,cuts=()):
        return supplement(self.solo,self.peer,self.live,set(cuts),self.raw)

    def test_registration(self):
        p=dict(start=11,end=35,anchors=[11,35],delta=20)
        row=np.array([[40,51,200,0],[53,57,0,180]])
        out=register(p,[row]*120,[1,3],10)
        self.assertEqual(out[6],[[(54,60,180)],[(41,54,200)]])
        self.assertNotIn(66,out)
        self.assertNotIn(5,out)
        with self.assertRaises(ValueError):register(p,[row],[0,3],10.07)

    def test_clock_and_side(self):
        w,=self.read()
        self.assertEqual(len(w['points']),38)
        self.assertFalse(any(g for f in self.solo['frames'] for g in f))
        self.peer={i:g[::-1] for i,g in self.peer.items()}
        self.assertEqual(self.read(),[])
        self.peer={i+9:g[::-1] for i,g in self.peer.items()}
        self.assertEqual(self.read(),[])

    def test_conflict_and_cuts(self):
        self.live[8]=False
        self.solo['frames'][12][0].append([54,50,1,200])
        self.solo['frames'][29][0]=[[x,30,x,190] for x in range(11)]
        self.solo['contrast']=[dict(side=0,end=21,start=23,points=[[74,50]])]
        paths=self.read({18})
        self.assertTrue(paths)
        for w in paths:
            a=w['first']
            b=a+len(w['points'])
            self.assertFalse(a<18<b)
            self.assertFalse(set(range(a,b))&{8,12,22,29})

    def test_blank_hud(self):
        for i in range(12,21):self.raw[i]=self.raw[i][:0]
        self.assertTrue(any(w['first']<=12 and w['first']+len(w['points'])>=21 for w in self.read()))
        self.peer={i:v for i,v in self.peer.items() if i<21}
        self.assertEqual(self.read(),[])

    def test_dip_after_extension(self):
        rows=[[[],[]] for _ in range(8)]
        rows[6][0].append([34,55,1,220])
        w=dict(side=0,first=2,points=[[50,50]]*3)
        self.assertEqual(stable_edges(rows,[],[w],[True]*8,set()),[])
        self.assertEqual(stable_edges(rows,[],[w],[True]*8,{6}),[w])

