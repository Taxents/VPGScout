"""Source custody, whole-fixture evaluation and exact repeated-glyph CTC."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import torch
from torch.nn import functional as F

from siege_engine.vision.ocr_corpus import Capture, read, strip
from siege_engine.vision.ocr_ctc import RosterScores
from siege_engine.vision.ocr_data import audit, load, measured, training
from siege_engine.vision.ocr_eval import _capture_quality, _positions, outcomes, rates
from siege_engine.vision.ocr_gpu import ALPHABET, Reader, ResidualReader, greedy, identify, read_model, tokenize
from siege_engine.vision.ocr_style import glyph_bank
from siege_engine.vision.ocr_candidate import Candidate, agreement, confirmed, observations as single_vote
from siege_engine.vision.name_reader import NameReader
from siege_engine.vision.observations import Observations


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.root = Path(self.home.name)

    def store(self, mid, *, image=17, vod=None, stamp=None):
        path = self.root / str(mid)
        obs = Observations.empty(mid, 9, (1, 90000), start_us=37, vod=vod or str(mid))
        obs.pts[:] = (np.arange(45) + 10) * 3000
        obs.pts[17] = np.iinfo(np.int64).min
        obs.live[:] = True
        obs.live[4] = False
        capture = Capture(path, mid=mid, start_us=37, vod=vod or str(mid),
                          source_sha=stamp or f"{mid:064x}", roster_sha="d" * 64)
        positions = [(i, 404, 211, "badge", 1) for i in [2, 3, 4]]
        teacher = [("MOON_21", .9), ("MOON_21", .8), ("MOON_27", .7)]
        crops = [np.full((24, 80, 3), image, np.uint8) for _ in positions]
        capture.record(positions, crops, [teacher] * 3)
        receipt = capture.finish(obs)
        self.obs = obs
        self.assertEqual(receipt["header"]["excluded"], 2)
        with self.assertRaises(RuntimeError):
            capture.finish(obs)
        self.assertFalse(capture.rows)
        return path

    def test_timing_joins_the_live_sensor_and_exact_benchmark(self):
        path = self.store(10)
        self.obs.meta.update(clock="presentation", board={"qualified":True},
                             ocr_crops=3, extra_crops=0)
        sensor = self.root / "10-0.npz"
        self.obs.save(sensor)
        receipt = json.loads((path / "receipt.json").read_bytes())
        bundle = dict(match=10, vod="10", source=receipt["header"]["source_sha"],
                      ocr_corpus=receipt, seconds=1.5, runs=[dict(live_ticks=8,
                      ocr_crops=3, extra_crops=0, clock_qualified=True)])
        report = self.root / "result.json"
        report.write_text(json.dumps(bundle))
        shard, data, proof = measured(path)
        self.assertTrue(proof["clock_qualified"])
        self.assertEqual(proof["excluded"],2)
        self.assertEqual(_positions(data),[(2,404.,211.,"badge",1)])
        table = RosterScores({"MOON_21":11},"cpu")
        hit = [(("MOON_21",.92), (11,.92), [11])]
        for verified, strict in (({"MOON_21"}, 1), (set(), 0)):
            answers = _capture_quality(shard,data,_positions(data),table,verified,hit)
            self.assertEqual(answers["base"]["roster_top1_recall"],1)
            self.assertEqual(answers["base"]["conservative_recall"],strict)
            self.assertEqual(answers["base_badge"]["counts"]["teacher_roster"],1)
            self.assertEqual(answers["paired"]["roster_top1_recall"], None)
        for key,value in (("match",11), ("source","f"*64), ("vod","111"), ("seconds",2)):
            report.write_text(json.dumps({**bundle,key:value}))
            with self.assertRaises(ValueError):
                measured(path)
        report.write_text(json.dumps(bundle))
        sensor.unlink()
        self.obs.live[2],self.obs.live[4] = False,True
        self.obs.save(sensor)
        with self.assertRaises(ValueError):
            measured(path)
        sensor.unlink()
        self.obs.live[2],self.obs.live[4] = True,False
        self.obs.pts[4] += 1
        self.obs.save(sensor)
        with self.assertRaises(ValueError):
            measured(path)

    def test_exact_source_clock_and_bounded_strips_only(self):
        path = self.store(10)
        head, data = read(path)
        self.assertEqual(head["mid"], 10)
        self.assertEqual(data["tick"].tolist(), [2])
        self.assertEqual(data["pts"].tolist(), [66000])
        self.assertEqual(data["images"].shape, (1, 32, 192, 3))
        self.assertEqual(data["names"][0, 2], "MOON_27")
        self.assertEqual(set(p.name for p in path.iterdir()), {"strips.npz", "receipt.json"})
        with self.assertRaises(FileExistsError):
            Capture(path, mid=10, vod="10", start_us=37, source_sha="a"*64, roster_sha="b"*64)
        with self.assertRaises(ValueError):
            strip(np.zeros((720, 1280, 3), np.uint8))

    def test_tampering_and_source_reuse_rejected(self):
        path = self.store(10)
        item = load(path)
        with self.assertRaises(ValueError):
            audit([item, load(self.store(11))], held=(11,))
        with self.assertRaises(ValueError):
            audit([item, load(self.store(12, image=61, vod="10"))], held=("12",))
        with self.assertRaises(ValueError):
            audit([item, load(self.store(13, image=62, stamp=f"{10:064x}"))], held=(13,))
        with self.assertRaises(ValueError):
            audit([item, item], held=(10,))
        with (path / "strips.npz").open("ab") as file:
            file.write(b"altered")
        with self.assertRaises(ValueError):
            read(path)

    def test_held_fixture_and_duplicate_images_never_get_training_credit(self):
        a = load(self.store(10))
        b = load(self.store(11, image=92))
        c = load(self.store(12))
        cohorts = [a, b, c]
        result = audit(cohorts, held=(11,))
        self.assertEqual(result["unique_train"], 1)
        self.assertEqual(result["unique_held"], 1)
        rows = list(training(cohorts, held=(11,)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "MOON_21")
        self.assertTrue(np.array_equal(rows[0][0], a.images[0]))
        self.assertFalse(np.array_equal(rows[0][0], b.images[0]))
        with self.assertRaises(ValueError):
            audit(cohorts, held=(13,))

    def test_style_review_cannot_add_a_held_or_invented_glyph(self):
        examples = [load(self.store(10)), load(self.store(1654178, image=81)),
                    load(self.store(1664557, image=142))]
        accepted = dict(image=examples[1].ids[0], position=1, digest="f"*64, symbol="O")
        path = self.root / "review.json"
        for rows in ([], [accepted], [accepted, accepted]):
            path.write_text(json.dumps(dict(schema=1,review="assistant_visual",accept=rows)))
            with self.assertRaises(ValueError):
                glyph_bank(examples, path)


class NetworkTests(unittest.TestCase):
    def test_two_readers_still_supply_one_conservative_exposure(self):
        table={"MOON":8,"STAR":9,"MOON2":8}
        position=(6,150,20,"badge",4)
        full=(("MOON",.97),(8,.97),[8,9],[-.2,-4.])
        partial=(("M0ON",.91),None,[8,9],[-1.,-5.])
        use=lambda a,b:agreement(position,table,{"MOON"},a,b)
        self.assertEqual(use(full,partial),use(partial,full))
        self.assertEqual(use(full,partial)["votes"],1)
        self.assertEqual(use(full,partial)["kind"],"handle")
        for alternate in ((("STAR",.82),None,[8,9],[-1.,-5.]),
                          (("MOON2",.98),(8,.98),[8,9],[-1.,-5.]),
                          (("M0ON",.91),None,[9,8],[-1.,-5.]),
                          (("M0ON",.91),None,[8,9],[-1.,-3.99]),
                          (("M0ON",.91),None,[8,9],[-2.401,-9.])):
            self.assertIsNone(use(full,alternate))
        self.assertIsNone(use(partial,partial))
        fields=list(zip(full,partial,partial,partial,strict=True))
        rows=list(confirmed([position,position],table,{"MOON"},fields))
        self.assertEqual(rows,[use(full,partial),None])
        with self.assertRaises(ValueError):
            list(confirmed([position],table,{"MOON"},fields))
        self.assertEqual(agreement((6,150,20,"caption",4),table,{"MOON"},full,partial)["kind"],"shirt")

    def test_duplicate_model_cannot_confirm_itself(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "probe.pt"
            path.write_bytes(b"fixture")
            from siege_engine.vision.ocr_corpus import sha, HELD
            path.with_suffix(".json").write_text(json.dumps(dict(model_sha=sha(path),version=2,
                training=dict(held=sorted(HELD),unique_train=100))))
            with self.assertRaises(ValueError):
                Candidate({"MOON":8},set(),(path,"plan",path,"other-plan"))

    def test_candidate_remains_one_vote_and_caption_is_never_an_account_handle(self):
        positions = [(i,150,20,s,4) for i,s in enumerate(
            ("badge","caption","caption","platform","platform","badge","other"))]
        words = [("MOON",.93), ("MOON",.93), ("MOON",.95), ("STAR",.96),
                 ("MOON",.98), ("NOPE",.99), ("MOON",.98)]
        answers = [(8,.93), (8,.93), (8,.95), (9,.96), (12,.98), (8,.99), (8,.98)]
        records = list(single_vote(positions,{"MOON":8,"STAR":9},{"MOON"},words,answers))
        self.assertEqual([(r["tick"],r["uid"],r["kind"]) for r in records],
                         [(0,8,"handle"), (2,8,"shirt"), (3,9,"display_name")])
        self.assertTrue(all(r["votes"] == 1 and "tag" not in r and "text" not in r
                            for r in records))

    def test_private_candidate_skips_cpu_ocr_and_rollback_loading(self):
        files = ("unused.pt","private")
        for kwargs in ({"recapture":True},{"status":True},{"corpus":object()},{"device":"cpu"}):
            with self.assertRaises(ValueError):
                NameReader({"MOON":8},{"MOON"},candidate=files,**kwargs)
        with patch("siege_engine.vision.ocr_candidate.Candidate") as implementation, \
                patch("siege_engine.vision.name_reader.transcripts",side_effect=AssertionError), \
                patch("siege_engine.vision.name_reader.ocr_gpu.read_model",side_effect=AssertionError):
            row = dict(tick=12,x=75,y=100,uid=8,kind="handle",votes=1,q=.99,marker=1)
            implementation.return_value.return_value = [row]
            reader = NameReader({"MOON":8},{"MOON"},candidate=files)
            self.addCleanup(reader.close)
            reader.pending = [((12,75,100,"badge",1), np.zeros((8,42,3),np.uint8))]
            self.assertEqual(reader.finish(),[row])
            self.assertEqual((reader.count,reader.recognized),(1,1))
            self.assertFalse(reader.pending)

    def test_two_layer_reader_and_legacy_rollback(self):
        model = ResidualReader().eval()
        self.assertEqual(sum(isinstance(m, torch.nn.Conv2d) for m in model.modules()), 6)
        self.assertTrue(model.memory.bidirectional)
        self.assertEqual(model.memory.num_layers, 2)
        self.assertEqual(len(ALPHABET), 37)
        with torch.inference_mode():
            self.assertEqual(tuple(model(torch.zeros(2, 3, 32, 192)).shape), (2, 48, 38))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "candidate.pt"
            for version, net in ((1, Reader()), (2, model)):
                torch.save(dict(version=version, alphabet=ALPHABET, state=net.state_dict()), path)
                self.assertIsInstance(read_model(path, "cpu"), type(net))
            torch.save(dict(version=4, alphabet=ALPHABET, state=model.state_dict()), path)
            with self.assertRaises(ValueError):
                read_model(path, "cpu")

    def test_roster_forward_matches_native_ctc_and_collapses_aliases(self):
        table = {"AAB": 44, "BO_B": 72, "BOBB": 72, "A0": 42}
        ranker = RosterScores(table, "cpu")
        logits = torch.randn(4, 17, 38, generator=torch.Generator().manual_seed(7))
        actual = ranker(logits)
        for k, tag in enumerate(ranker.labels):
            target = torch.tensor([tokenize(tag)] * len(logits))
            reference = -F.ctc_loss(logits.log_softmax(2).transpose(0, 1), target,
                                    torch.tensor([17] * 4), torch.tensor([len(tag)] * 4),
                                    reduction="none")
            torch.testing.assert_close(actual[:, k], reference)
        accounts, scores = ranker.top(logits, 3)
        self.assertTrue(all(set(row) == {44, 72, 42} for row in accounts.tolist()))
        torch.testing.assert_close(scores[:, 0], actual.max(1).values)

    def test_compact_readout_preserves_exact_acceptance_and_large_account_ids(self):
        player = 2 ** 48 + 55
        texts = ["MOO_N", "MOON", "MOLN", "UNKNOWN", ""]
        raw = torch.full((len(texts), 20, 38), -24.)
        for row, tag in zip(raw, texts, strict=True):
            ids = [v for k in tokenize(tag) for v in (k, 0)]
            row[torch.arange(20), ids + [0]*(20-len(ids))] = 18.
        for table in ({"MOO_N":player}, {"MOON":player, "MOO_N":player, "MOLN":77}):
            ranker = RosterScores(table, "cpu")
            words, answers, ranks, values = ranker.recognize(raw)
            self.assertEqual(words, greedy(raw))
            self.assertEqual(answers, identify(raw, table))
            self.assertEqual(answers[0], (player,1.))
            self.assertEqual(answers[-2:], [None, None])
            self.assertEqual(ranks, ranker.top(raw)[0].tolist())
            self.assertEqual(values, ranker.top(raw)[1].tolist())

    def test_teacher_and_private_reference_denominators_are_distinct(self):
        titles = ["ABC", "ABC", "ABX"]
        test = [(titles, [.9, .8, .91], "key"), (titles, [.91, .81, .89], "other")]
        report = rates(outcomes(test, {"ABC": 11}, [("ABD", .95), ("ABC", .91)],
                                [None, (11, .91)], [[11, 12], [12, 11]], {"key": "ABD"}))
        self.assertEqual(report["roster_top1_recall"], .5)
        self.assertEqual(report["conservative_recall"], .5)
        self.assertEqual(report["student_cer"], 0.)
        self.assertEqual(report["teacher_cer"], 1 / 3)
        self.assertEqual(report["counts"]["visual"], 1)
        self.assertEqual(report["counts"]["crops"], 2)


if __name__ == "__main__":
    unittest.main()
