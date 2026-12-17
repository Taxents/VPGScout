import unittest
from copy import deepcopy
import numpy as np
from .pair_crossing import resolve,edges


def sample(reverse=False,turn=False):
    rows=[]
    frames=[]
    for t in range(17):
        group=[]
        labels=[]
        if t<=6 or t>=10:
            x=min(t,16-t) if turn else t
            for n,(a,b) in enumerate([(30+2*x,50),(59-2*x,53)]):
                group.append([a,b,n+(2 if t>=10 else 0),233])
                colour=6+(1-n if reverse and t>=10 else n)
                labels.append([a,b,233,0,0,0,colour,222])
        rows.append(np.array(labels,dtype=np.uint8))
        frames.append([group,[]])
    return rows,frames


class Crossings(unittest.TestCase):
    def test_broken_pair(self):
        rows,frames=sample()
        before=deepcopy(frames)
        events=resolve(rows,frames,[])
        self.assertEqual(frames,before)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]['outgoing'],[2,3])
        self.assertEqual(events[0]['links'][0]['points'][1],[46.,50.])

    def test_turn_and_reversed_labels(self):
        for args in [(False,True),(True,False)]:
            self.assertFalse(resolve(*sample(*args),[]))

    def test_no_bridge_over_cut(self):
        for cut in (7,8,9,10):
            self.assertFalse(resolve(*sample(),[cut]))

    def test_same_colour(self):
        rows,frames=sample()
        for row in rows:
            if len(row):row[:,6]=6
        self.assertFalse(resolve(rows,frames,[]))

    def test_duplicate_exit(self):
        rows,frames=sample()
        for i in range(10,17):
            frames[i][0].append([50,55,4,230])
            rows[i]=np.vstack([rows[i],[50,55,230,0,0,0,6,240]])
        self.assertFalse(resolve(rows,frames,[]))

    def test_full_and_collision(self):
        for extra in ([[46,50,5,220]],[[20+k,10,5+k,220] for k in range(10)]):
            rows,frames=sample()
            frames[8][0].extend(extra)
            self.assertFalse(resolve(rows,frames,[]))

    def test_no_sparse_flank(self):
        self.assertEqual(edges({0:(2,1,6,210),2:(3,1,6,210)},2,-1),{2:(3,1)})

