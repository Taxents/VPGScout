import unittest

import numpy as np

from siege_engine.vision.camera import classify,evidence


def angle(net,stand=True):
    # Oblique vanishing point. Turf on one flank but no horizontal
    # broadcast horizon. Only an independently visible net may reject it.
    rgb=np.zeros((180,320,3),np.uint8)
    grass=[48,136,35]
    rgb[60:]=grass
    if not stand:
        rgb[:]=grass
    rgb[52:60,106:214]=grass
    rgb[52:57,14:67]=grass
    if net:
        rgb[123:172:4,92:228]=250
        if net=="both":
            rgb[123:172,92:228:4]=250
    return evidence(rgb)


class OrientationTests(unittest.TestCase):
    def test_panning_keeper_has_both_net_directions_and_stands(self):
        both=angle("both")
        self.assertEqual(both[1:],(1,1,0))
        self.assertEqual(angle(False)[2],0)
        self.assertEqual(angle("horizontal")[2],0)
        self.assertEqual(angle("both",False)[2:],(0,1))
        self.assertEqual(classify([both]*24+[angle(False)]*6).state,"unsupported")

    def test_replays_and_missing_pitch_are_not_rejected_as_keeper_cameras(self):
        row=angle("both")
        self.assertEqual(classify([row]*9).state,"uncertain")
        self.assertEqual(classify([row]*8+[angle(False)]*22).state,"uncertain")
        self.assertEqual(classify([row]*23+[angle("both",False)]*7).state,"uncertain")
        self.assertEqual(classify([]).state,"uncertain")
        self.assertEqual(classify([angle(False,False)]*20).state,"eligible")
