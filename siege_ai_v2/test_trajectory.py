from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
import torch
from .trajectory import resolve,merge,proposals
from .radar_observations import save,read,extract,FIELDS
from .train_radar import synth


class TrackingTrial(TestCase):
    def test_long_bridge_needs_return_and_local_evidence(self):
        a,b=(0,30,40,.94),(48,54,40,.94)
        peaks={i:[(i,30+i/2,40,.9)] for i in range(1,48)}
        pred,chain=resolve(a,b,peaks,24,True)
        self.assertEqual(pred[24],[42,40])
        self.assertEqual(len(chain),47)
        self.assertIsNone(resolve(a,b,{t:p for t,p in peaks.items() if not 10<t<38},24,True))
        self.assertIsNone(resolve(a,(48,200,40,.98),peaks,24,True))

    def test_cannot_join_different_segments_from_an_empty_gap(self):
        a,b=(0,30,40,.94),(8,32,40,.94)
        self.assertIsNone(resolve(a,b,{},24,True))
        self.assertEqual(resolve(a,b,{},24,False)[0][4],[31,40])

    def test_same_team_collision_rejects_both(self):
        tr=dict(frames=[dict(team=[]) for _ in range(3)])
        m=dict(fills={},spans=[],counts={})
        proposals=[dict(samples=[(1,[50+k,61])],symbol=k) for k in (6,7)]
        self.assertEqual(merge(tr,m,proposals),[])
        self.assertFalse(m['fills'])

    def test_no_links_through_cuts_or_disputes(self):
        tr=dict(fps=6,frames=[dict(team=[] if i==2 else [[6,30,44,1,.95]]) for i in range(5)])
        m=dict(boundaries=[],fills={})
        rows=[np.empty((0,len(FIELDS)),np.uint8) for _ in range(10)]
        d=dict(live=[True]*5)
        self.assertEqual(len(proposals(tr,rows,d,m,set())),1)
        self.assertFalse(proposals(tr,rows,d,m,{(2,6)}))
        m['boundaries']=[3]
        self.assertFalse(proposals(tr,rows,d,m,set()))
        m['boundaries']=[]
        d['live'][2]=False
        self.assertFalse(proposals(tr,rows,d,m,set()))

    def test_synthetic_triplets_and_independent_shape(self):
        x,y=synth(3,'cpu',motion=True)
        self.assertEqual(tuple(x.shape),(3,9,32,32))
        self.assertEqual(tuple(y.shape),(3,32,32))
        scores=torch.zeros((1,15,128,224))
        scores[0,6,45,80]=.38
        scores[0,8,45,80]=.31
        row,=extract(scores,[np.zeros((128,224,3),np.uint8)])
        self.assertEqual(row.shape,(1,13))
        self.assertEqual(row[0,:10].tolist(),[80,45,176,0,0,0,6,97,8,79])

    def test_palette_randomization_and_matching(self):
        from .check_disc import score
        x,y=synth(4,'cpu',motion=True,triangles=True,variant=True,mixed_discs=True)
        self.assertEqual(tuple(x.shape),(4,9,32,32))
        self.assertEqual(tuple(y.shape),(4,32,32))
        self.assertEqual(dict(score([(30,42),(31,42)],[(30,42,.95)])),
                         dict(correct=1,extra=0,missing=1))

    def test_competing_branch_and_unreachable_speck(self):
        a,b=(0,30,40,.98),(12,32,40,.98)
        pool={6:[(6,29,40,.96),(6,33,40,.97)]}
        self.assertIsNone(resolve(a,b,pool,24,False))
        pool.update({5:[(5,29,40,.95)],7:[(7,29,40,.95)]})
        self.assertIsNotNone(resolve(a,b,pool,24,False))

    def test_geometry_retains_duplicate_colours_without_assigning_names(self):
        from .anonymous_geometry import geometry
        markers=np.array([[20+i*20,35,245,0,0,0,6,240,7,5,128,128,128] for i in range(6)],np.uint8)
        tri,disc=geometry([markers]*6,[True]*5+[False],[0,2])
        self.assertEqual(list(map(len,tri)),[0,0,6,6,6,0])
        self.assertFalse(any(disc))
        self.assertTrue(all(len(p)==3 for p in tri[3]))
        with self.assertRaises(ValueError):geometry([markers],[],[])

    def test_source_bound_archive(self):
        with TemporaryDirectory() as t:
            path=Path(t)/'obs.npz'
            points=[np.zeros((1,13),np.uint8),np.empty((0,13),np.uint8)]
            save(path,points,mid=1,vod='3',start=10,fps=6,live=[True],cuts=[0],model='a',track_key='key')
            data=dict(tracking=dict(start=10,fps=6,frames=[{}]),match_id=1,vod='3',model='a',track_key='key')
            d=dict(live=[True],cuts=[0])
            self.assertEqual(list(map(len,read(path,data,d))),[1,0])
            with self.assertRaises(ValueError):read(path,data,dict(d,cuts=[]))
            with self.assertRaises(ValueError):read(path,dict(data,track_key='other'),d)

