from unittest import TestCase
from .pitch_ball import recover, supplement, infer


class PitchBallTests(TestCase):
    def setUp(self):
        self.camera = {i:(30+i*3,45) for i in range(10)}
        self.raw = {i:self.camera[i] for i in (0,4)}

    def fill(self, supports=(), blocked=()):
        return recover(self.raw,self.camera,set(supports),set(blocked),6)

    def test_bracketed_path_only(self):
        out = self.fill()
        self.assertEqual(set(out),{1,2,3})
        self.assertEqual(out[2],([36,45],'camera-checked path',0,4))
        self.assertEqual(self.raw,{0:(30,45),4:(42,45)})
        self.raw.pop(4)
        self.assertFalse(self.fill())

    def test_missing_camera_cut_or_conflict_stops_whole_flight(self):
        for i in range(5):
            self.assertFalse(self.fill(blocked=[i]))
        self.camera[2] = (36,30)
        self.assertFalse(self.fill())
        self.camera.pop(2)
        self.assertFalse(self.fill())

    def test_foot_anchors_and_contradiction(self):
        self.assertEqual(self.fill([4,5,6])[5],((45,45),'camera at feet',5,5))
        self.raw[4] = (150,45)
        self.assertNotIn(5,self.fill([4,5,6]))
        self.assertNotIn(6,self.fill([4,5,6]))
        self.assertNotIn(4,self.fill([4,5,6]))

    def test_too_long_or_implausible(self):
        self.raw = {0:self.camera[0],6:self.camera[6]}
        self.assertFalse(self.fill())
        self.camera = {i:(30+i*19,45) for i in range(4)}
        self.raw = {0:self.camera[0],3:self.camera[3]}
        self.assertFalse(self.fill())

    def test_isolated_contradiction_requires_two_camera_flanks(self):
        raw = {2:(170,90)}
        candidates,conflicts = infer(raw,self.camera,{1,3},set(),6)
        self.assertEqual(conflicts,{2:[36,45]})
        self.assertEqual(raw,{2:(170,90)})
        for supports,blocks in [({1},set()),({1,3},{2}),({1,3},{1})]:
            self.assertFalse(infer(raw,self.camera,supports,blocks,6)[1])
        raw[1] = (169,90)
        self.assertFalse(infer(raw,self.camera,{1,3},set(),6)[1])

    def test_wrong_ledger_rejected(self):
        data = dict(tracking=dict(frames=[]),projection=dict(fit=True),control=dict(track_key='stale'))
        with self.assertRaises(ValueError):
            supplement(data,dict(ball=[1]),{ },[],{})

