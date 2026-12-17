"""Versioned read-only inference assets for the local match worker.

The public worker can select only a compiled-in package for its GPU and
Torch ABI. It has no RPC option for a model, DLL, plan directory or hash.
The pack coexists with the original weights and both TensorRT caches.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import tempfile


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT/"siege-studio/runtime"
BINDING = Path(__file__).with_name("models")/"trt10-ascii37-v3.json"
SHA = "bd34f406c10e7a83d4b2b236257826b3ea1b490f43673215cdb79167a3ecbf5e"
FOLDER = "vision-"+SHA[:16]


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def manifest():
    data = BINDING.read_bytes().replace(b"\r\n", b"\n")
    if BINDING.resolve() != BINDING.absolute() or hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Unverified inference package description")
    return json.loads(data)


def _checked(base, name, sha):
    p = base/name
    if (p.resolve() != p.absolute() or not p.is_relative_to(base) or not p.is_file()
            or _digest(p) != sha):
        raise ValueError(f"Unverified inference asset {p.name}")
    return p


def _validate(root, runtime, doc):
    for name, sha in doc["files"].items():
        _checked(root,name,sha)
    for folder,files in doc["plans"].items():
        for name,sha in files.items():
            _checked(runtime/"plans"/folder,name,sha)
    if "optimized" in doc:
        _optimized(root,doc)


def _optimized(root,doc):
    """Bind the plan, source graph, batch split and both independent panels."""
    spec=doc["optimized"]
    key="layout12/"+spec["evidence"]
    report=json.loads(_checked(root,key,doc["files"][key]).read_bytes())
    if (report["trt"]!=doc["runtime"] or report["torch"]!=doc["torch"]
            or report["activation_mib"]!=117 or len(set(report["sources"].values()))<2):
        raise ValueError("Detector receipt and execution environment differ")
    expected={(source,n,i) for source in report["sources"] for n in (12,48) for i in range(0,n,12)}
    by_shape={}
    for member in spec["members"]:
        r=report["plans"][member]
        inputs=doc["plans"][r["folder"]]
        graphs=[v for k,v in inputs.items() if k.endswith(".onnx")]
        name="layout12/"+member+".engine"
        panel=r["panel"]
        keys={(q["file"],q["count"],q["offset"]) for q in panel}
        if (graphs!=[r["graph"]] or r["sha"]!=doc["files"][name] or
                keys!=expected or len(panel)!=len(keys) or r.get("independent") or
                r["nominal"]!=r["split"] or r["split"]<=0):
            raise ValueError("Incompatible detector plan evidence")
        for metrics in [r["metrics"],*(q["metrics"] for q in panel)]:
            if (metrics["outliers"]!=0 or not metrics["peaks"]>0
                    or not 0<=metrics["error_px"]<=1.5 or not 0<=metrics["score"]<=.02):
                raise ValueError("Detector failed reference peak parity")
        shape=r["model"],*r["shape"]
        if shape in by_shape:
            raise ValueError("Duplicate detector shape")
        by_shape[shape]=(r["folder"],_checked(root,name,r["sha"]),r["split"])
    return by_shape


def identity(runtime=RUNTIME):
    root = runtime/FOLDER
    if not root.exists() and not root.is_symlink():
        return None
    doc = manifest()
    _validate(root,runtime,doc)
    return SHA


def stage(evidence, runtime=RUNTIME):
    """Provision one exact version atomically without replacing an earlier one."""
    if identity(runtime) is not None:
        return runtime/FOLDER
    doc = manifest()
    _checked(evidence/"names07","ocr_eval04trt10_02.json",doc["evaluation"])
    if runtime.resolve(strict=True) != runtime.absolute():
        raise ValueError("Redirected worker runtime")
    with tempfile.TemporaryDirectory(prefix=".staging-vision-",dir=runtime) as temp:
        target = Path(temp)/FOLDER
        for name,sha in doc["files"].items():
            origin = evidence/("profiling10" if name.endswith(".dll") else
                             "scout09" if name.startswith("layout12/") else "names07")
            src = _checked(origin,name,sha)
            dest = target/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            with src.open("rb") as reader, dest.open("xb") as writer:
                shutil.copyfileobj(reader,writer)
        _validate(target,runtime,doc)
        target.rename(runtime/FOLDER)
    return runtime/FOLDER


@dataclass(frozen=True,slots=True)
class Profile:
    root: Path
    native: object

    def files(self):
        return tuple(path for version in ("04","02") for path in
                     (self.root/f"ascii37-{version}.pt",self.root/f"ascii37-plan{version}-trt10"))

    def extractor(self, check, *, extra_views=False):
        from .extractor import Extractor
        return Extractor(backend="auto",decode="threaded",check=check,batch=8,
                         field_motion=True,overlap=True,fused=True,native_heads=True,
                         align_hud=True,edge_ball=True,graphs=True,fast_resize=True,packed=True,
                         resident=True,defer_motion=True,pack_lines=True,
                         shared_trt=True,trt_native=self.native,activation_mib=117,
                         defer_hud=True,prefetch_hud=True,recycle_frames=True,
                         direct_slab=True,fuse_reference=True,
                         marker_recovery=True,keeper_marks=True,mark_aperture=True,
                         cross_ball=True,perspective=extra_views,contact_feet=extra_views)

    def reader(self):
        return dict(candidate=self.files(),trt_native=self.native,fast_heads=True)


def open_profile(runtime=RUNTIME):
    """Return no profile on a different GPU or an unprovisioned worker."""
    import torch
    if not torch.cuda.is_available() or not (runtime/FOLDER).exists():
        return None
    doc = manifest()
    device = torch.cuda.get_device_properties(0)
    if (device.name!=doc["gpu"] or 10*device.major+device.minor!=doc["sm"]
            or str(torch.__version__)!=doc["torch"]):
        return None
    if identity(runtime)!=SHA:
        raise ValueError("Inference package unavailable")
    from .native10 import Native
    from . import trt_runtime
    root = runtime/FOLDER
    native = Native(root,doc["files"]["studio_trt10.dll"],
                    runtime=runtime/"v3-trt10/Lib/site-packages/tensorrt_libs")
    if native.version!=doc["runtime"] or native.abi!=2:
        raise ValueError("Unsupported inference package ABI")
    # Bind the actual directories selected by the normal signature lookup,
    # including the parity receipts which decide fallback per detector shape.
    verified = {runtime/"plans"/p for p in doc["plans"]}
    actual = {trt_runtime.checked(k,native) for k in trt_runtime.MODELS if k!="ocr"}
    if actual!=verified:
        raise ValueError("Mismatched sensor plan set")
    native.certified=_optimized(root,doc)
    return Profile(root,native)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("stage","check"))
    parser.add_argument("--evidence",type=Path)
    opts = parser.parse_args()
    if opts.action=="stage":
        if opts.evidence is None:
            parser.error("Staging requires the verified evidence directory")
        stage(opts.evidence.resolve(strict=True))
    key = identity()
    if key is None:
        raise FileNotFoundError("The vision package has not been staged")
    doc = manifest()
    print(json.dumps(dict(profile=doc["profile"],reader=doc["reader"],sha256=key,
                          files=len(doc["files"]),detectors=len(doc["plans"]))))


if __name__ == "__main__":
    main()
