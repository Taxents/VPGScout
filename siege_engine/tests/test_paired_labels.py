"""Cross-sensor identity checks on independently clocked player exposures."""
from collections import Counter
import unittest
from unittest.mock import patch

import numpy as np
import torch

from siege_engine.scouting.attribution import Attribution, Cue, tracklets
from siege_engine.scouting.paired_labels import recover
from siege_engine.scouting.recognition import _measured
from siege_engine.tests.test_recognition import source, observation
from siege_engine.tracking.timeline import CUT
from siege_engine.vision.name_reader import NameReader
from siege_engine.vision.paired_labels import candidates, select


class ExposureTests(unittest.TestCase):
    def setUp(self):
        self.tr, self.obs = source(450)
        self.obs.meta["timebase"] = self.tr.meta["timebase"]
        self.obs.pts[2::5] = self.tr.pts
        self.roster = {100: dict(role="CM", side=0)}
        self.obs.reads = [observation(40), dict(observation(41), paired=True)]

    def readings(self, paired):
        return list(_measured(self.tr, self.obs, {100: 0, 101: 0}, tracklets(self.tr),
                              Counter(), paired=paired))

    def resolve(self, assigned=(), keepers=(), orientation=0):
        return recover(self.tr, self.obs, tracklets(self.tr), self.readings(False),
                       self.readings(True), assigned, {100: 0, 101: 0}, orientation, keepers)[0]

    def test_same_fragment_and_opposite_parity_yield_only_two_measured_secondary_names(self):
        self.assertEqual([x[0].tick for x in self.readings(False)], [40])
        self.assertEqual([x[0].tick for x in self.readings(True)], [41])
        cues = self.resolve()
        self.assertEqual([(c.tick, c.kind, c.direct) for c in cues],
                         [(40, "paired_handle", False), (41, "paired_handle", False)])
        identity = Attribution(self.tr, self.roster, cues, allow_keeper=False)
        self.assertEqual(set(identity.credits), {(40, 0), (41, 0)})
        for credit in identity.credits.values():
            self.assertEqual((credit.tier, credit.identity_start, credit.identity_end), (2, 40, 42))
        self.assertFalse(self.resolve(keepers={100}))
        self.assertFalse(self.resolve(orientation=1))
        self.assertFalse(self.resolve(orientation=None))
        self.assertFalse(self.resolve(assigned=[Cue(0, 101, 42, "handle")]))
        self.assertFalse(Attribution(self.tr, {100: dict(role="GK", side=0)}, cues,
                                     allow_keeper=False).credits)

    def test_a_neighbour_never_votes_for_its_primary_or_overrides_a_conflict(self):
        self.obs.reads[1].update(votes=1)
        self.assertFalse(self.resolve())
        self.obs.reads[1].update(votes=3, uid=101)
        self.assertFalse(self.resolve())
        self.obs.reads[1].update(uid=100, tick=43)
        self.assertFalse(self.resolve())
        self.obs.reads[1].update(tick=40)
        self.assertFalse(self.resolve())
        self.obs.reads[1].update(tick=41)
        self.obs.reads.append(observation(42, 101))
        self.assertFalse(self.resolve())

    def test_no_pair_through_missed_pts_or_cuts_or_untrusted_radar(self):
        self.obs.pts[41 * 5 + 2] = np.iinfo(np.int64).min
        self.assertFalse(self.resolve())
        self.obs.pts[41 * 5 + 2] = self.tr.pts[41]
        self.tr.flags[41] |= CUT
        self.assertFalse(self.resolve())
        self.tr.flags[41] = self.tr.flags[40]
        self.obs.cut[41] = True
        self.assertFalse(self.resolve())
        self.obs.cut[41] = False
        self.tr.meta["misregistered_hud"] = [[41, 42]]
        self.assertFalse(self.resolve())
        self.tr.meta.pop("misregistered_hud")
        self.obs.radar[41, 0] = (111, 64, 0, 245, 0)
        self.assertFalse(self.resolve())
        self.obs.radar[41, 0] = (111, 64, 245, 0, 0)
        self.assertTrue(self.resolve())
        self.tr.disputes[41] |= 1
        self.assertFalse(self.resolve())

    def test_swapping_clocks_or_source_fixtures_abstains(self):
        self.obs.meta["match_id"] = 10
        self.assertFalse(self.resolve())
        self.obs.meta["match_id"] = 9
        self.obs.meta["timebase"] = [1, 30]
        self.assertFalse(self.resolve())

    def test_shirt_needs_three_visible_footprints_and_independent_repeated_panel(self):
        self.obs.reads.append(observation(42))
        for row in self.obs.reads:
            row["kind"] = "shirt"
        self.assertFalse(self.resolve())
        self.obs.meta["status"] = [dict(tick=t, uid=100, side=1, number=8, q=.86)
                                   for t in (40, 41, 225)]
        cues = self.resolve()
        self.assertEqual([c.tick for c in cues], [40, 41, 42])
        self.assertEqual({c.kind for c in cues}, {"panel_shirt"})
        self.obs.meta["status"][-1]["number"] = 9
        self.assertFalse(self.resolve())
        self.obs.meta["status"][-1]["number"] = 8
        self.obs.meta["status"][1]["side"] = 0
        self.assertFalse(self.resolve())
        self.obs.meta["status"][1]["side"] = 1
        self.obs.meta["status"].append(dict(tick=40, uid=100, side=0, number=8, q=.89))
        self.assertFalse(self.resolve())
        self.obs.meta["status"].pop()
        self.obs.reads.pop()
        self.assertFalse(self.resolve())


class CaptureTests(unittest.TestCase):
    def test_select_recognizes_new_pixels_without_supplying_the_answer(self):
        hits = [observation(4)]
        samples = [((t, x, 218, "badge", 0), None)
                   for t, x in [(1, 480), (3, 480), (5, 550), (5, 485)]]
        self.assertEqual(select(hits, samples), [1, 3])
        self.assertEqual(select(hits + [observation(6)], samples), [])
        self.assertEqual(select([dict(hits[0], votes=1)], samples), [])

    def test_single_candidate_uses_the_second_image_and_retains_contradictory_name(self):
        rgb = torch.zeros((3, 720, 1280, 3), dtype=torch.uint8)
        rgb[1] = 77
        players = torch.zeros((3, 32, 7))
        players[:, 0, :4] = torch.tensor([480., 270., 30., .9])
        players[:, 1, :4] = torch.tensor([210., 270., 30., .9])
        def crop(rgb, bodies, stamps, *, phase=0):
            if phase:
                self.assertEqual(stamps.tolist(), [5])
                self.assertEqual(int(rgb[0, 0, 0, 0]), 77)
                self.assertEqual(float(bodies[0, 1, 3]), 0.)
            value = np.full((32, 80, 3), int(rgb[0, 0, 0, 0]), dtype=np.uint8)
            yield (int(stamps[0]), 480, 218), value
        class Engine:
            def text_recognizer(self, images):
                return [("STONE" if im[0, 0, 0] == 0 else "BRICK", .96) for im in images], 0.
        reader = NameReader({"STONE": 100, "BRICK": 101}, {"STONE", "BRICK"},
                            device="cpu", engine=Engine(), recapture=True)
        try:
            with patch("siege_engine.vision.name_reader.heads", side_effect=crop):
                reader.add(rgb, players, [4, 5, 7])
                rows = reader.finish()
            self.assertEqual([(r["tick"], r["uid"], r.get("paired", False)) for r in rows],
                             [(4, 100, False), (5, 101, True)])
            self.assertEqual(reader.extra_crops, 1)
        finally:
            reader.close()
        self.assertFalse(candidates(rgb, players, np.array([4, 6, 8]), None, None,
                                    [((4, 480, 218, "badge", 0), None)]))


if __name__ == "__main__":
    unittest.main()
