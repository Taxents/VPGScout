"""Resource failures cannot be hidden behind a successful process exit."""
import sys
import unittest
from unittest.mock import patch


class ResourceTests(unittest.TestCase):
    def test_deferred_release_failure_is_recorded_and_hook_restored(self):
        from siege_engine.benchmark_endurance import Resources
        class InterruptedFrame:
            def __del__(self):
                raise OSError("private diagnostic detail")
        with patch.object(sys,"unraisablehook") as outer:
            monitor=Resources()
            try:
                obj=InterruptedFrame()
                obj.loop=obj
                del obj
            finally:
                report=monitor.finish()
            self.assertIs(sys.unraisablehook,outer)
            self.assertEqual(report["cleanup_errors"],{"OSError":1})
            self.assertNotIn("private",str(report))
            self.assertEqual(outer.call_count,1)
