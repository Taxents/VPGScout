"""Power-loss rehearsal using only private test directories and the two real clients."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from siege_engine import release as r
from siege_engine.legacy_bundle import included


class ArchivePaths(unittest.TestCase):
    def test_only_old_code_and_models_can_enter_the_bundle(self):
        for name in ("siege_ai_v2/a.py","siege-studio/dist/models/model.onnx","tools/test.py"):
            self.assertTrue(included(name))
        for name in ("siege-studio/dist/data/private.sqlite","tools/private.txt","siege_engine/daemon.py"):
            self.assertFalse(included(name))
        for name in ("../siege_ai_v2/a.py","/siege_ai_v2/a.py",r"..\a.py","D:/code.py"):
            with self.assertRaises(ValueError):
                included(name)


@unittest.skipUnless(os.environ.get("SIEGE_RELEASE_FIXTURE"), "requires a pinned pre-v3 fixture and both clients")
class CutoverTests(unittest.TestCase):
    def test_interruption_after_sql_and_after_switch(self):
        origin=Path(os.environ["SIEGE_RELEASE_FIXTURE"]).resolve(strict=True)
        self.assertIn("backups",origin.parts)
        with tempfile.TemporaryDirectory(prefix="studio-upgrade-") as directory:
            root=Path(directory).resolve()
            source=root/"local"
            prepared=root/"trial"
            archive=root/"bundle"
            r.clone_data(origin/"data",source/"data",full=False)
            old=r.fresh_copy(origin/r.EXE,source/r.EXE)
            self.assertTrue(old.resolve().is_relative_to(root))
            self.assertNotEqual(source,r.SOURCE.resolve())
            self.assertNotEqual(r.checksum(old),r.checksum(r.CANDIDATE))
            with patch.object(r,"ARCHIVE",archive):
                trial=r.prepare(prepared,source=source,full=False)
                with patch.object(r,"require_closed",side_effect=[None,BlockingIOError("became active")]):
                    with self.assertRaisesRegex(BlockingIOError,"became active"):
                        r.upgrade(prepared,source=source)
                backup=source/"data"/(r.DB+".pre_v3.bak")
                original=r.checksum(backup)
                self.assertEqual(r.checksum(old),trial["original"])
                durable=r.save
                def power_loss(path,data):
                    if path==source/r.RECEIPT:
                        raise InterruptedError("power loss")
                    return durable(path,data)
                with patch.object(r,"require_closed"),patch.object(r,"save",side_effect=power_loss):
                    with self.assertRaises(InterruptedError):
                        r.upgrade(prepared,source=source)
                self.assertEqual(r.checksum(old),trial["binary"])
                self.assertFalse((source/r.RECEIPT).exists())
                with patch.object(r,"require_closed"):
                    result=r.upgrade(prepared,source=source)
                self.assertEqual(r.upgrade(prepared,source=source)["binary"],trial["binary"])
                self.assertEqual(r.checksum(backup),original)
                self.assertEqual(result["protected"],trial["protected"])
                self.assertTrue((source/r.RECEIPT).exists())
                self.assertEqual(len(list(archive.glob("r0-*"))),2)
