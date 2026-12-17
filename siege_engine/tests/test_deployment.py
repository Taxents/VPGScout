"""An inference pack must be bound to the exact detector set and runtime."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from siege_engine.vision import deployment as d
from siege_engine.vision import parity, trt_runtime


class PackageTests(unittest.TestCase):
    def setUp(self):
        base=tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        root=Path(base.name).resolve()
        src=self.src=root/"input"
        rt=self.rt=root/"runtime"
        def place(parent,name):
            file=parent/name
            file.parent.mkdir(exist_ok=True,parents=True)
            data=name.encode()
            file.write_bytes(data)
            return hashlib.sha256(data).hexdigest()
        doc=dict(files={"studio_trt10.dll":place(src/"profiling10","studio_trt10.dll"),
                        "word/manifest.json":place(src/"names07","word/manifest.json")},
                 evaluation=place(src/"names07","ocr_eval04trt10_02.json"),
                 plans={"ball":{"a.engine":place(rt/"plans/ball","a.engine")}})
        self.mock=patch.object(d,"manifest",return_value=doc)
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def test_staged_copy_is_idempotent_and_prior_build_survives_tampering(self):
        self.assertIsNone(d.identity(self.rt))
        self.assertIsNone(d.open_profile(self.rt))
        old=self.rt/"vision-older"
        old.write_bytes(b"old")
        package=d.stage(self.src,self.rt)
        self.assertEqual(d.identity(self.rt),d.SHA)
        self.assertEqual(d.stage(self.src,self.rt),package)
        (package/"studio_trt10.dll").write_bytes(b"other")
        with self.assertRaisesRegex(ValueError,"Unverified"):
            d.stage(self.src,self.rt)
        self.assertEqual((package/"studio_trt10.dll").read_bytes(),b"other")
        self.assertEqual(old.read_bytes(),b"old")

    def test_torn_staging_leaves_no_installed_package(self):
        with patch.object(d.shutil,"copyfileobj",side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                d.stage(self.src,self.rt)
        self.assertIsNone(d.identity(self.rt))
        self.assertEqual([x.name for x in self.rt.iterdir()],["plans"])
        (self.rt/"plans/ball/a.engine").write_bytes(b"alternative")
        with self.assertRaisesRegex(ValueError,"a.engine"):
            d.stage(self.src,self.rt)
        self.assertIsNone(d.identity(self.rt))

    def test_evidence_and_recognition_receipts_are_bound(self):
        for relative in ("ocr_eval04trt10_02.json","word/manifest.json"):
            file=self.src/"names07"/relative
            original=file.read_bytes()
            file.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError,"Unverified"):
                d.stage(self.src,self.rt)
            self.assertIsNone(d.identity(self.rt))
            file.write_bytes(original)


class ParityTests(unittest.TestCase):
    def test_pack_description_is_fixed_and_complete(self):
        binding=d.manifest()
        self.assertEqual(len(binding["plans"]),7)
        self.assertEqual(len(binding["files"]),13)
        self.assertEqual(binding["optimized"]["members"],["ball-720-nchw"])
        self.assertTrue(all(any(k.endswith(".onnx") for k in files)
                            for files in binding["plans"].values()))
        with patch.object(d,"SHA","0"*64):
            with self.assertRaisesRegex(ValueError,"Unverified"):
                d.manifest()

    def test_selected_plan_and_workspace_use_identical_pinned_path(self):
        import torch
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            path=root/"alternate.engine"
            path.write_bytes(b"checked read-only substitute")
            native=SimpleNamespace(certified={("ball",720,1280):(root.name,path,3)})
            calls=[]
            class Model:
                engine=None
                def __init__(self,src,**kwargs):
                    self.path=src
                def __call__(self,batch):
                    calls.append((self.path,len(batch)))
                    return batch
            with (patch.object(trt_runtime,"checked",return_value=root),
                  patch.object(trt_runtime,"eligible",return_value=set()),
                  patch.object(trt_runtime,"Plan",Model)):
                detector=trt_runtime.Detector("ball",native=native)
                self.assertEqual(list(detector.permitted_plans((720,1280))),[path])
                self.assertEqual(list(detector.permitted_plans((540,960))),[])
                data=torch.zeros(1).expand(7,1,720,1280)
                with patch.object(torch,"cat",side_effect=lambda rows:len(rows)):
                    self.assertEqual(detector.isolated()(data),3)
                self.assertEqual(calls,[(path,3),(path,3),(path,1)])
                detector.pool=SimpleNamespace(cap=lambda *_:2)
                with self.assertRaisesRegex(ValueError,"reservation"):
                    detector(data)
                native.certified[("ball",720,1280)]=("other",path,3)
                with self.assertRaisesRegex(ValueError,"incompatible"):
                    trt_runtime.Detector("ball",native=native)

    def test_panel_gaps_and_outliers_veto_an_otherwise_intact_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            path=root/"layout12"
            path.mkdir()
            binary=path/"b.engine"
            binary.write_bytes(b"test")
            digest=d._digest(binary)
            evaluation=path/"panel.json"
            good=dict(peaks=10,outliers=0,error_px=1.5,score=.02)
            panels=[dict(file=key,count=n,offset=i,metrics=dict(good))
                    for key in ("one","two") for n in (12,48) for i in range(0,n,12)]
            record=dict(panel=panels,model="ball",shape=[720,1280],graph="graph",folder="set",
                        sha=digest,nominal=3,split=3,metrics=dict(good))
            report=dict(plans={"b":record},sources={"one":"a","two":"b"},activation_mib=117,
                        torch="cuda",trt="10")
            doc=dict(optimized=dict(members=["b"],evidence=evaluation.name),
                     plans={"set":{"g.onnx":"graph"}},runtime="10",torch="cuda",
                     files={"layout12/b.engine":digest})
            def read():
                evaluation.write_text(json.dumps(report))
                doc["files"]["layout12/panel.json"]=d._digest(evaluation)
                return d._optimized(root,doc)
            self.assertEqual(read(),{("ball",720,1280):("set",binary,3)})
            for key,invalid in (("outliers",1),("score",.025),("error_px",float("nan")),("peaks",0)):
                panels[0]["metrics"][key]=invalid
                with self.assertRaisesRegex(ValueError,"parity"):
                    read()
                panels[0]["metrics"]=dict(good)
            panels.pop()
            with self.assertRaisesRegex(ValueError,"evidence"):
                read()

    def test_approval_is_disallowed_after_a_second_clip_fails(self):
        first=dict(peaks=33,error_px=1.,score=.01,outliers=0,max_pixel_delta=.02)
        second=dict(peaks=52,error_px=4.,score=.4,outliers=1,max_pixel_delta=.013)
        report=parity.combine([{"a":first},{"a":second}])
        self.assertEqual(report["a"],dict(second,peaks=85,max_pixel_delta=.02))
        with self.assertRaises(ValueError):
            parity.combine([{"a":first},{"b":second}])
        with self.assertRaises(ValueError):
            parity.combine([{"a":dict(first,error_px=float('nan'))}])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            name="224x128.engine"
            for value,allowed in ((next(iter(trt_runtime.COUNTEREXAMPLES)),set()),("a"*64,{(128,224)})):
                (root/"manifest.json").write_text(json.dumps({"plans":{name:value}}))
                (root/"accuracy.json").write_text(json.dumps({"passed":{name:value}}))
                self.assertEqual(trt_runtime.eligible(root,"triangles"),allowed)
