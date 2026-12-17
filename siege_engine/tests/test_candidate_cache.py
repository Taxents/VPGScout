"""Exercise process and stream ownership while running real CPU CTC rankings."""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
import torch

from siege_engine.vision import ocr_candidate as ocr
from siege_engine.vision.name_reader import NameReader
from siege_engine.vision.ocr_ctc import RosterScores
from siege_engine.vision.ocr_gpu import tokenize


class CandidateCacheTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.files = []
        for i in range(2):
            weight = root / f"{i}.pt"
            weight.write_bytes(f"weights {i}".encode())
            weight.with_suffix(".json").write_text(json.dumps(dict(
                model_sha=ocr.sha(weight), version=2,
                training=dict(held=sorted(ocr.HELD), unique_train=15))))
            folder = root / f"plan-{i}"
            folder.mkdir()
            for asset in ("192x32.engine", "manifest.json", "ascii37-crnn-v1.onnx"):
                (folder / asset).write_bytes(f"{i}/{asset}".encode())
            self.files.extend((weight,folder))
        self.native = object()
        self.stream = Mock()
        self.current = stack.enter_context(patch.object(torch.cuda, "current_stream", return_value=self.stream))
        self.load = stack.enter_context(patch.object(ocr, "load_plan", side_effect=self.plan))
        self.score = stack.enter_context(patch.object(ocr, "RosterScores",
                                               side_effect=lambda table,_: RosterScores(table, "cpu")))
        convert = torch.from_numpy
        def upload(image):
            result = Mock()
            result.to.return_value = convert(image)
            return result
        stack.enter_context(patch.object(torch, "from_numpy", side_effect=upload))
        self.cache = ocr.CandidateCache()
        stack.callback(self.cache.close)

    @staticmethod
    def plan(folder, weight, *, native):
        def infer(image):
            logits = torch.full((len(image),8,38),-11.)
            for i,ch in enumerate(tokenize("STAR")):
                logits[:,2*i,ch] = 11.
                logits[:,2*i+1,0] = 11.
            return logits
        return infer

    def reader(self, uid=7, registered=True):
        reader = NameReader({"STAR":uid,"SOMEONE":28}, {"STAR"} if registered else set(),
                            candidate=self.files,trt_native=self.native,candidate_cache=self.cache)
        self.addCleanup(reader.close)
        return reader

    def measure(self, reader):
        return reader.candidate.measured([(14,61.,52.,"platform",3)], np.zeros((1,32,192,3),np.uint8))

    def test_one_pair_multiple_jobs_with_new_uids_and_authority(self):
        a = self.reader()
        self.assertEqual(self.load.call_count,0)
        first = self.measure(a)
        a.close()
        b = self.reader(12,False)
        second = self.measure(b)
        self.assertEqual(self.measure(b), second)
        self.assertEqual([(r["uid"],r["kind"]) for r in first+second],
                         [(7,"handle"),(12,"display_name")])
        self.assertEqual(self.load.call_count,2)
        self.assertEqual(self.score.call_count,2)
        self.assertIsNot(a.candidate.scorer,b.candidate.scorer)
        self.assertIsNone(b.candidate.engine)
        self.assertTrue(all(call.kwargs["native"] is self.native for call in self.load.call_args_list))
        self.cache.close()
        self.cache.close()
        self.stream.synchronize.assert_called_once()
        with self.assertRaises(RuntimeError):
            self.measure(b)
        with self.assertRaises(RuntimeError):
            self.reader()

    def test_package_mutation_before_first_use_and_between_jobs(self):
        reader = self.reader()
        path = self.files[1] / "manifest.json"
        original = path.read_bytes()
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"changed before use"):
            self.measure(reader)
        self.assertEqual(self.load.call_count,0)
        path.write_bytes(original)
        self.measure(reader)
        for path,_ in ocr._package(self.files):
            with self.subTest(asset=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b"\n")
                with self.assertRaises(ValueError):
                    self.reader()
                path.write_bytes(original)
        self.assertEqual(self.load.call_count,2)

    def test_runtime_stream_process_and_overlapping_inference_rejected(self):
        a = self.reader()
        self.measure(a)
        with self.assertRaises(ValueError):
            ocr.Candidate(a.table,a.verified,self.files,native=object(),candidate_cache=self.cache)
        self.current.return_value = object()
        with self.assertRaisesRegex(RuntimeError,"stream"):
            self.measure(a)
        self.current.return_value = self.stream
        with patch.object(ocr.os,"getpid",return_value=-1), self.assertRaisesRegex(RuntimeError,"process"):
            self.measure(a)
        with self.cache._exclusive(), self.assertRaisesRegex(RuntimeError,"in use"):
            self.measure(a)
        self.assertEqual(self.measure(a)[0]["uid"],7)

    def test_failed_secondary_does_not_store_partial_pair(self):
        self.load.side_effect = [object(),ValueError("broken plan")]
        a = self.reader()
        with self.assertRaisesRegex(ValueError,"broken plan"):
            self.measure(a)
        self.assertIsNone(self.cache._engines)
        self.load.side_effect = self.plan
        self.assertEqual(self.measure(a)[0]["uid"],7)
        self.assertEqual(self.load.call_count,4)

    def test_incomplete_inference_disables_future_reuse(self):
        reader = self.reader()
        with patch.object(reader.candidate,"_measure",side_effect=RuntimeError("enqueue")):
            with self.assertRaisesRegex(RuntimeError,"enqueue"):
                self.measure(reader)
        with self.assertRaisesRegex(RuntimeError,"Closed"):
            self.reader()

    def test_uncached_mode_and_cancelled_flush_remain_independent(self):
        with self.assertRaises(ValueError):
            NameReader({},(),candidate_cache=self.cache)
        with self.assertRaises(ValueError):
            NameReader({},(),candidate_cache=self.cache,candidate=self.files[:2])
        reader = self.reader()
        reader.check = Mock(side_effect=InterruptedError())
        reader.pending.append(((4,45,13,"badge",0),np.zeros((10,12,3),np.uint8)))
        with self.assertRaises(InterruptedError):
            reader.flush()
        self.load.assert_not_called()
        for files in (self.files,self.files[:2]):
            own = NameReader({"STAR":10},{"STAR"},candidate=files,trt_native=self.native)
            self.addCleanup(own.close)
            self.assertEqual(self.measure(own)[0]["uid"],10)
        self.assertIsNone(self.cache._engines)
        self.assertEqual(self.load.call_count,3)
