from __future__ import annotations

import copy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from siege_engine.daemon import Watchdog
from siege_engine.scouting.events import FAILURE, SUCCESS, UNKNOWN
from siege_engine.scouting.profiles import Sample
from siege_engine.scouting.value import Models
from siege_engine.tracking.solver import preserve_prefix
from siege_engine.tracking.timeline import LIVE, RADAR, REFERENCE, Timeline
from siege_engine.vision.decoder import Source, grid_tick


class ClockTests(unittest.TestCase):
    def test_jitter_does_not_duplicate_a_centre_or_invent_a_dropped_frame(self):
        src = Source(Path("."), 0, 1280, 720, 1, 90000, 0, 9000000, 30000, 1001, "h264")
        ticks = []
        for n in range(1600):
            if n == 822:
                continue
            pts = round(n * 3003 / 90) * 90
            ticks.append(grid_tick(src, pts, 30, 0, ticks[-1] if ticks else None))
        self.assertTrue(all(b > a for a,b in zip(ticks, ticks[1:])))
        self.assertEqual(ticks[822] - ticks[821], 2)
        self.assertEqual(src.timestamp("1234.5"), 111105000)
        self.assertEqual(src.microseconds(90000), 1000000)

    @staticmethod
    def track():
        x = Timeline.empty(111, 2**35 + np.arange(32)*15015, (1,90000))
        x.flags[:] = LIVE
        x.xy[:] = [72.543, 12.591]
        x.source[:] = RADAR
        x.source[3,20] = REFERENCE
        x.z[2:5] = [1.01, 2.45, .8]
        return x

    def test_timeline_reproducibility_and_reference_abstention(self):
        x = self.track()
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "track.npz"
            s = x.save(p)
            a = Timeline.load(p, s)
            self.assertEqual(a.summary()["supported"], 31)
            self.assertEqual(a.summary()["direct"], 31)
            np.testing.assert_array_equal(x.pts, a.pts)
            np.testing.assert_allclose(x.xy, a.xy, rtol=0, atol=.00101)
            np.testing.assert_allclose(x.z, a.z, equal_nan=True)
            self.assertEqual(x.save(Path(t) / "copy.npz"), s)
            with self.assertRaises(ValueError):
                Timeline.load(p, "0"*64)
            x.xy[8,0,0] += 1
            with self.assertRaises(FileExistsError):
                x.save(p)

    def test_revision_is_bound_to_matching_pts(self):
        x = self.track()
        y = copy.deepcopy(x)
        y.xy += 1
        preserve_prefix(y, x, 20)
        np.testing.assert_array_equal(y.xy[:20], x.xy[:20])
        self.assertTrue((y.xy[20:] > x.xy[20:]).all())
        y.pts[4] += 1
        with self.assertRaises(ValueError):
            preserve_prefix(y, x, 20)

    def test_invalid_claims_rejected(self):
        x = self.track()
        x.flags[1] = 0
        with self.assertRaises(ValueError):
            x.validate()
        x.flags[1] = LIVE
        x.pts[1] = x.pts[0]
        with self.assertRaises(ValueError):
            x.validate()


class EvidenceTests(unittest.TestCase):
    def test_child_cannot_consume_the_first_worker_request(self):
        import subprocess
        import sys
        # Exercise the process descriptors, not just Python's sys.stdin.
        # The helper starts before the worker reads its first UTF-8 request.
        child = """import os,subprocess,sys
from siege_engine.daemon import private_stdio
source,sink=private_stdio()
with source,sink:
    assert not os.get_inheritable(source.fileno())
    assert not os.get_inheritable(sink.fileno())
    subprocess.run([sys.executable,'-B','-c',
        'import sys; assert not sys.stdin.read(); print("helper text")'],check=True)
    print("library text")
    sink.write(source.readline())
"""
        line='{"jsonrpc":"2.0","id":1,"params":{"player":"Hélo"}}\n'.encode()
        result=subprocess.run([sys.executable,"-B","-u","-c",child],input=line,
                              capture_output=True,timeout=12,check=True)
        self.assertEqual(result.stdout.replace(b"\r\n",b"\n"),line)
        self.assertIn(b"helper text",result.stderr)

    def test_unknowns_both_bound_and_disqualify_a_rate(self):
        s = Sample()
        for v in (SUCCESS, SUCCESS, FAILURE, SUCCESS, SUCCESS):
            s.add(11, v)
        self.assertFalse(s.ok())
        s.add(12, UNKNOWN)
        self.assertFalse(s.ok())
        s.add(12, FAILURE)
        self.assertEqual(s.bounds(), (4/7, 5/7))
        self.assertTrue(s.ok())
        for _ in range(3):
            s.add(12, UNKNOWN)
        self.assertFalse(s.ok())

    def test_small_shot_sample_stays_blank(self):
        fit = Models({1: {"chances": [[92,31,1], [66,55,0]], "controls": []}})
        self.assertFalse(fit.summary["chances"]["available"])
        self.assertFalse(fit.summary["controls"]["available"])
        for outcome in (SUCCESS, FAILURE, UNKNOWN):
            self.assertEqual(fit.amounts(1, "shot", outcome, {"origin":[92,31]}), {})
            self.assertEqual(fit.amounts(1, "pass", outcome, {"origin":[42,21],
                                                             "destination":[90,31]}), {})

    def test_manual_pause_survives_game_exit_and_unknown_process_state(self):
        active = [False]
        def probe():
            if active[0] is None:
                raise PermissionError
            return active[0]
        gate = Watchdog(test=probe)
        try:
            self.assertFalse(gate.stop.is_set())
            active[0] = True
            gate.poll()
            self.assertTrue(gate.stop.is_set())
            gate.pause(True)
            active[0] = False
            gate.poll()
            self.assertTrue(gate.stop.is_set())
            gate.pause(False)
            self.assertFalse(gate.stop.is_set())
            active[0] = None
            gate.poll()
            self.assertTrue(gate.stop.is_set())
        finally:
            gate.close()
        self.assertTrue(gate.stop.is_set())
