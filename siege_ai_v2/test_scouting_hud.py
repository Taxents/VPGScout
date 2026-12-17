from unittest import TestCase

import cv2
import numpy as np

from . import scouting_hud as hud
from .scouting_radar_retry import weights_for


def lineup(index=0, blue=True):
    out = np.zeros((22, 13), np.uint8)
    out[:11, :2] = np.array([(35+i*4, 27+i) for i in range(11)])
    out[:11, 2] = 241
    out[11:, :2] = np.array([(127+i*5+index%7, 26+(i+index//7)%50) for i in range(11)])
    out[11:, 3] = 238
    out[11:, 10:] = [192,122,107] if blue else [253,252,239]
    return out


class AlternateRadar(TestCase):
    def test_require_colour_separation_multiple_blocks_and_movement(self):
        records = [lineup(i) for i in range(380)]
        live = [True]*len(records)
        self.assertTrue(hud.confirmed(records, live, hud.BLUE))
        self.assertFalse(hud.confirmed(records, live, hud.SLOPE))
        self.assertFalse(hud.confirmed([records[0]]*380, live, hud.BLUE))
        self.assertFalse(hud.confirmed(records, [i<220 for i in range(380)], hud.BLUE))
        self.assertFalse(hud.confirmed(records, [False]*380, hud.BLUE))
        self.assertFalse(hud.confirmed(records, live, "unregistered"))
        self.assertFalse(hud.confirmed(records[:-1], live, hud.BLUE))
        white = [lineup(i,False) for i in range(380)]
        self.assertTrue(hud.confirmed(white, live, hud.SLOPE))
        self.assertFalse(hud.confirmed(white, live, hud.BLUE))

    def test_white_outline_in_source_grid_and_reprojection(self):
        src = np.zeros((160,256,3), np.uint8)
        src[:] = [52,94,63]
        points = [(72,39),(130,70),(207,115)]
        for point in points:
            cv2.circle(src, point, 4, (17,17,17), -1, cv2.LINE_AA)
            cv2.circle(src, point, 2, (242,242,242), -1, cv2.LINE_AA)
        detections = hud.white_discs(src)
        self.assertEqual(len(detections), 3)
        xy = cv2.perspectiveTransform(np.float32([points]),hud.INVERSE)[0]
        self.assertTrue(all(np.min(np.linalg.norm(detections[:,:2]-p,axis=1))<1 for p in xy))
        self.assertTrue((detections[:,3]>210).all())

    def test_a_line_and_coloured_icons_cannot_fake_a_formation(self):
        src = np.full((160,256,3), 63, np.uint8)
        cv2.line(src, (58,0), (93,157), (250,250,250), 3)
        cv2.circle(src, (125,71), 3, (20,40,248), -1, cv2.LINE_AA)
        cv2.circle(src, (191,123), 3, (255,51,7), -1, cv2.LINE_AA)
        self.assertFalse(len(hud.white_discs(src)))
        with self.assertRaises(ValueError):
            hud.white_discs(src[1:])

    def test_no_duplicate_claim_from_other_reader(self):
        rows = np.zeros((4,13),np.uint8)
        rows[:,:2] = [[80,70],[85,70],[80,69],[157,41]]
        rows[:,2] = [231,221,0,17]
        rows[:,3] = [0,0,0,241]
        rows[:,4] = [0,0,241,0]
        discs = np.zeros((1,13),np.uint8)
        discs[0,:4] = [80,70,0,253]
        original = rows.copy()
        main = hud.assign_discs(rows, discs)
        other = hud.assign_discs(rows, discs, include=False)
        self.assertEqual(main[:,:2].tolist(), [[80,70],[85,70]])
        self.assertEqual(other[:,:2].tolist(), [[85,70]])
        self.assertTrue(np.array_equal(rows, original))
        self.assertFalse(main[:,4].any())
        self.assertEqual(int((main[:,3]>0).sum()), 1)
        self.assertFalse(other[:,3].any())

    def test_retry_uses_the_registered_model(self):
        for kind in ("discs","triangles","white"):
            self.assertEqual(weights_for(kind).name, "recovery-"+kind+"-v1.pt")
        with self.assertRaises(ValueError):
            weights_for("../unregistered")
