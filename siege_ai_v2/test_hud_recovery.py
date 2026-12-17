import unittest
import numpy as np
from .hud_geometry import strip,landmarks,classify,normalize
from .hud_recovery import recover_layout,links,weak_paths,reconstruct


def row(dx=0,q=240):
    return np.array([[x+dx,55,q,0] for x in range(20,100,20)]+
                    [[x+dx,80,0,245] for x in range(20,100,20)],dtype=np.uint8)


class TestHudRecovery(unittest.TestCase):
    def test_alignment(self):
        im=np.zeros((720,1280,3),np.uint8)
        im[566:586,[547,730]]=255
        radar=strip(im)
        self.assertEqual(classify([landmarks(radar)]*5),[2]*5)
        self.assertGreater(normalize(radar,2)[64,9,0],240)
        self.assertGreater(normalize(radar,2)[64,212,0],240)
        self.assertTrue(np.array_equal(normalize(radar,1),im[566:694,528:752]))
        self.assertRaises(ValueError,normalize,radar,0)
        self.assertEqual(classify([[80,0,0,0]]*4),[0]*4)
        self.assertEqual(classify([[50]*4]*8),[0]*8)
        self.assertEqual(classify([]),[])

    def test_disappearance(self):
        rows=[row(i) for i in range(5)]
        live=[True]*5
        s=[1,0,0,0,1]
        self.assertEqual(recover_layout(rows,s,live,[]),[1]*5)
        self.assertEqual(recover_layout(rows,s,live,[3]),s)
        self.assertEqual(recover_layout(rows,s,live,[],2),s)
        for mask in ([2,0,0,0,2],[1,0,0,0,2],[0,0,0,0,1],[1,0,0,0,0]):
            self.assertEqual(recover_layout(rows,mask,live,[]),mask)
        rows[2]=row()[:4]
        self.assertEqual(recover_layout(rows,s,live,[]),s)
        self.assertEqual(reconstruct(rows,s,live,[])[2],[[]]*5)

    def test_anchors_and_ambiguity(self):
        self.assertFalse(links(np.array([[50,50]]),np.array([[49,50],[51,50]])))
        rows=[row(i,q) for i,q in enumerate([240,150,150,240,150])]
        live=[True]*5
        out=weak_paths(rows,live,[])
        self.assertEqual([int(r[0,2]) for r in out],[240,215,215,240,150])
        self.assertEqual(rows[1][0,2],150)
        for barrier in ([1],[2],[3]):
            self.assertEqual(weak_paths(rows,live,barrier)[2][0,2],150)
        live[2]=False
        self.assertEqual(weak_paths(rows,live,[])[1][0,2],150)
        rows=[row(0,q) for q in [240]+[150]*5+[240]]
        self.assertEqual(weak_paths(rows,[True]*7,[])[1][0,2],150)



class TestRegisteredScanner(unittest.TestCase):
    def test_batch_invariance(self):
        from .registered_radar import RegisteredScanner
        def run(batch):
            scan=RegisteredScanner(lambda ims:[tuple(int(im[64,112,0]) for im in ims[i:i+3])
                                              for i in range(len(ims)-2)],batch)
            im=np.zeros((240,224,3),np.uint8)
            for i in range(100):
                im[:]=i
                if i<28 or i>70:im[150:170,[9,212]]=250
                elif i>34:im[96:116,[19,202]]=250
                scan.append(im,wide=True,cut=i in (17,36,99))
                self.assertLess(len(scan.pending),batch+6)
            result=scan.finish()
            self.assertRaises(RuntimeError,scan.append,im,wide=True)
            return result
        rows,modes,evidence=run(1000)
        self.assertEqual(len(rows),100)
        self.assertEqual(rows[17],(17,17,18))
        self.assertEqual(rows[99],(99,99,99))
        for i in range(1,len(rows)):
            if modes[i]!=modes[i-1]:
                self.assertEqual(rows[i-1][-1],i-1)
                self.assertEqual(rows[i][0],i)
        for size in (1,5,12,48):
            self.assertEqual(run(size),(rows,modes,evidence))

    def test_review_joins(self):
        from .hud_review import display
        team=[[[20,55,1]],[],[[24,55,1]]]
        live=[True]*3
        blank=np.empty((0,4))
        rows=[row(),blank,row(4)]
        self.assertEqual(display(team,rows,live,[],2)[1],[[22,55,1,'join']])
        self.assertEqual(display(team,rows,live,[2],2)[1],[])
        rows[1]=row(2)
        self.assertEqual(display(team,rows,live,[],2)[1][0],[22,55,None,'unlinked'])
        self.assertEqual(display(team,rows,[True,False,True],[],2)[1],[])

