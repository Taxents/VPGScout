"""An animated bright overlay can mimic several coherent radar trajectories."""
import unittest

import numpy as np

from siege_engine.tests.test_ball import scene
from siege_engine.tracking import ball, ball_flight, ball_motion
from siege_engine.tracking.timeline import CUT, ORIGIN, SCALE


def clutter():
    obs, track, _, _ = scene(n=26, radar=0., camera=0.)
    track.camera[:, :2] = [22., 44.]
    t = np.arange(26)
    for k in range(3):
        points = np.column_stack((52.+k*7+.25*t, np.full(len(t), 48.+4*k)))
        obs.radar[:, k, :2] = np.rint(points/SCALE+ORIGIN)
        obs.radar[:, k, 4] = 252
    return obs, track


def run(obs, track, *, anchor=()):
    c = ball.candidates(obs, track)
    flight = ball_flight.Flights.empty(len(track.pts))
    scores = np.full((len(track.pts), 13), .92)
    anchors = np.zeros(len(track.pts), bool)
    anchors[list(anchor)] = True
    ball_motion._panel_interference(track, c, flight, scores, anchors, np.zeros_like(anchors),
                                    ball_motion._competing_radar(c))
    return scores, flight


class PanelTests(unittest.TestCase):
    def test_false_radar_sweep_does_not_win_with_confidence_alone(self):
        o, t = clutter()
        scores, flight = run(o, t)
        self.assertTrue(np.all(scores[:, 8:11] == 0))
        self.assertTrue(flight.uncertainty[:, 8:11].all())
        scores, flight = run(o, t, anchor=[8, 9])
        self.assertTrue(np.all(scores[8:10, 8:11] > .9))
        self.assertFalse(flight.uncertainty[8:10].any())

    def test_an_off_screen_peak_alone_is_not_an_interference_burst(self):
        o, t = clutter()
        o.radar[:, 1:] = 0
        scores, flight = run(o, t)
        self.assertTrue(np.all(scores[:, 8] > .9))
        self.assertFalse(flight.uncertainty.any())

    def test_never_quarantine_evidence_across_a_cut(self):
        o, t = clutter()
        t.flags[13] |= CUT
        o.radar[13:, 1:] = 0
        scores, flight = run(o, t)
        self.assertTrue(np.all(scores[:13, 8] == 0))
        self.assertTrue(np.all(scores[13:, 8] > .9))
        self.assertFalse(flight.uncertainty[13:].any())
