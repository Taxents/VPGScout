import unittest

from .cross_view_motion import body_links, candidates, separate, project_marks


class CameraTest(unittest.TestCase):
    def setUp(self):
        self.tr = dict(frames=[dict(team=[]) for _ in range(10)], fps=6, start=0)
        for t in (0, 9):
            self.tr['frames'][t]['team'] = [[6, 90+t, 60, 10+t, .94]]
        self.detail = dict(cuts=[], live=[True]*10, fps=6, offset=0, feet=[[]]*10)
        self.layer = dict(boundaries=[], fills={})
        self.path = {6: {i: [90+i, 60, .9] for i in range(1,9)}}

    def attempt(self, blocked=()):
        return candidates(self.tr, self.detail, self.layer, self.path, blocked)

    def test_skip(self):
        for i in [3,4]:
            del self.path[6][i]
        self.assertEqual(len(self.attempt()[0]['samples']), 8)
        del self.path[6][5]
        self.assertFalse(self.attempt())

    def test_bounds(self):
        self.assertTrue(self.attempt())
        self.assertFalse(self.attempt({(5,6)}))
        self.detail['cuts'] = [9]
        self.assertFalse(self.attempt())
        self.detail['cuts'] = []
        self.detail['live'][5] = False
        self.assertFalse(self.attempt())

    def test_rival_position(self):
        self.tr['frames'][2]['team'] = [[4,92,60,14,.91]]
        self.assertNotIn(2, separate(self.tr,self.path,set())[6])

    def test_unmarked_ambiguity(self):
        p = {6: {1:[91,60,.9], 3:[93,60,.9]}}
        bodies = {2:[[92,60]]}
        def resolve():
            return body_links(self.tr,self.detail,p,bodies,set())[6]
        self.assertEqual(resolve()[2][2], .55)
        bodies[2].append([93,60])
        self.assertNotIn(2,resolve())
        bodies[2].pop()
        p[7] = p[6]
        self.assertNotIn(2,resolve())

    def test_wrong_timeline(self):
        with self.assertRaises(ValueError):
            project_marks(self.tr,self.detail,[])

    def test_conflicting_mark(self):
        self.path[6][4] = [130,60,.93]
        self.assertFalse(self.attempt())

