from unittest import TestCase
from copy import deepcopy
import numpy as np
from .icon_occlusion import recover


class Icon(TestCase):
    def setUp(self):
        self.frames=[dict(team=[],ball=[40+i,60]) for i in range(9)]
        self.temporal=[np.empty((0,10)) for _ in range(18)]
        for i in (0,8):
            self.frames[i]['team']=[[6,40+i,60,i+1,.95]]
            self.temporal[2*i]=np.array([[40+i,60,255,0,0,0,6,255,4,0]])
        self.cam={6:{i:[40+i,60,.85] for i in (2,4,6)}}
        self.tr=dict(frames=self.frames,slots=[dict(symbol=6,role='RCB')],fps=6)
        self.live=[True]*9
        self.layer=dict(analysis_eligible=False,boundaries=[],fills={},spans=[],counts={})
        self.blocked=set()

    def attempt(self):
        return recover(self.tr,deepcopy(self.layer),self.live,self.blocked,self.cam,self.temporal,
                       np.array([[10*i,0,0] for i in range(10)]))

    def test_ball_veto_only(self):
        before=deepcopy(self.tr)
        w,=self.attempt()
        self.assertEqual(self.tr,before)
        self.assertEqual(w['samples'],[(i,[40+i,60]) for i in range(1,8)])
        for f in self.frames:f['ball'][1]+=1
        self.assertEqual(self.attempt(),[w])
        self.frames[3]['ball'][1]+=8
        self.assertFalse(self.attempt())
        self.frames[3]['ball']=None
        self.assertFalse(self.attempt())

    def test_cuts_disputes_and_collisions(self):
        self.layer['boundaries']=[4]
        self.assertFalse(self.attempt())
        self.layer['boundaries']=[]
        self.live[6]=False
        self.assertFalse(self.attempt())
        self.live[6]=True
        self.blocked.add((5,6))
        self.assertFalse(self.attempt())
        self.blocked.clear()
        self.frames[6]['team']=[[7,45,59,3,.99]]
        self.assertFalse(self.attempt())

    def test_requires_colour_flanks_and_marks(self):
        self.temporal[7]=np.array([[20,41,255,0,0,0,6,225,4,0]])
        self.assertFalse(self.attempt())
        self.temporal[7]=np.empty((0,10))
        self.temporal[16][0,7]=0
        self.assertFalse(self.attempt())
        self.temporal[16][0,7]=255
        self.cam[6].pop(4)
        self.assertFalse(self.attempt())

    def test_no_reentry_or_credit(self):
        self.layer['icon_windows']=1
        with self.assertRaises(ValueError):self.attempt()
        del self.layer['icon_windows']
        self.layer['analysis_eligible']=True
        with self.assertRaises(ValueError):self.attempt()

