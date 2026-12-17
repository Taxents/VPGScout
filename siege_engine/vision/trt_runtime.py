"""Locally compiled, device-specific inference plans. A plan is never loaded from a VOD.

Use 'python -m siege_engine.vision.trt_runtime build'. Each spatial size has its
own plan and a dynamic batch. Keeping the ROI and full frames separate lets the
builder select suitable convolution kernels for each. TensorRT 10 is strongly
typed explicitly. The 11.x parser already takes the precision from the graph.
The reference and the exported net both use FP16.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

import torch

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "siege_ai_v2" / "models"
CACHE = ROOT / "siege-studio" / "runtime" / "plans"
MODELS = {
    "ball": "ball-motion-v1",
    "dark": "ball-dark-v1",
    "players": "camera-players-v1",
    "classic": "flat-radar-v2",
    "discs": "recovery-discs-v1",
    "triangles": "recovery-triangles-v1",
    "white": "recovery-white-v1",
    "ocr": "ascii37-crnn-v1",
}
RADAR = ("discs", "triangles", "white")
# An earlier single-recording certificate cannot override a subsequently
# observed counterexample for the same binary. Rebuilt plans are assessed
# independently against the complete parity suite.
COUNTEREXAMPLES = {
    # 360 real peaks, five outliers in the second 60-second recording.
    "1be8471dd357daa47ae7ae32a39782e0e1a4f91b80c5aebd3ce5847ce57c1780":
        "twitch_2952248929_4200_60s.mp4",
    # Native 10.16, 117 MiB split, two interleaved sets of 12 and 48
    # windows on each recording. Recheck under the actual production
    # batch split. Even one displaced peak is a failed profile.
    "4783b672e1d6499f852cf0d1ed290aa4ec59fb73973edcdf922e6451c0ddfa93": "motion 720p",
    "07fc1be026bd0f866dbbba0e1fbb4841728adf6e3b702986f71d4994fabd7bf4": "dark 720p",
    "96bd2fc7011456f7f993a573239b4b9069f5237330d09dd532c0fbb20f5a4011": "dark 540p",
    "60a3b073314c3a9c80b09cc120185d75e61dfb2cc0a1eac6319bd69b5dffb74c": "players 540p",
    "134f234d83a593bf02fd2e8486d09f1485f67bd40f9ddb29e28231e631dfe8fe": "classic 128p",
    "86d3feaabc229e62bf57f230fa26ef9fec2084ae4705f26eabb2e5766d42c4d7": "discs 128p",
    "0e25963c1ecc12496b3ba3c75e8478f350936bf4881b2a028fc043afffa8a58e": "white 128p",
}
# h, w, optimal batch, largest batch, channels
SHAPES = {
    "ball": ((720, 1280, 6, 12, 5), (540, 960, 8, 16, 5), (160, 160, 24, 64, 5)),
    "players": ((540, 960, 8, 16, 3), (384, 384, 12, 32, 3)),
    "ocr": ((24, 128, 48, 192, 1),),
    "classic": ((128, 224, 6, 24, 3),),
}
SHAPES["dark"] = tuple((*s[:4], 3) for s in SHAPES["ball"])
for _key in RADAR:
    SHAPES[_key] = ((128, 224, 12, 48, 15),)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def replace_bytes(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(value)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def weights(name):
    if name == "ocr":
        return CACHE.parent / "weights" / (MODELS[name] + ".pt")
    return WEIGHTS / (MODELS[name] + ".pt")


def reference(name, device="cuda"):
    path = weights(name)
    if name in RADAR:
        from siege_ai_v2.recovery_radar import model
        net = model(weights=path, device=device)
        # The second output of recovery weights was never trained for colour.
        net = torch.nn.Sequential(net.body, net.shape)
    elif name == "classic":
        from siege_ai_v2.classic_radar import load
        net = load(device, path)
    elif name == "dark":
        from siege_ai_v2.camera_ball import load
        net = load(device, path)
    elif name == "ball":
        from siege_ai_v2.temporal_ball import load
        net = load(device, path)
    elif name == "players":
        from siege_ai_v2.fast_players import load
        net = load(device, path)
    elif name == "ocr":
        from .ocr_gpu import read_model
        net = read_model(path, device)
    else:
        raise KeyError(name)
    return net.eval().half() if torch.device(device).type == "cuda" else net.eval().float()


def version(native=None):
    if native is not None:
        return native.version
    import tensorrt as trt
    return trt.__version__


def signature(name,native=None):
    p = torch.cuda.get_device_properties(0)
    return dict(graph=2, name=MODELS[name], weights=digest(weights(name)),
                trt=version(native), gpu=p.name, sm=p.major * 10 + p.minor,
                profiles=[list(s) for s in SHAPES[name]], torch=str(torch.__version__))


def directory(name, info):
    key = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()[:16]
    return CACHE / (MODELS[name] + "-" + key)


def plan_file(folder, h, w):
    return folder / f"{w}x{h}.engine"


def export(name, folder):
    import io
    import onnx
    net = reference(name, "cpu").half()
    h, w, _, _, channels = SHAPES[name][-1]
    axes = {"image": {0: "batch"}, "scores": {0: "batch"}}
    if name != "ocr":
        axes["image"].update({2: "h", 3: "w"})
        axes["scores"].update({2: "oh", 3: "ow"})
    stream = io.BytesIO()
    torch.onnx.export(net, torch.zeros((1, channels, h, w), dtype=torch.half),
                      stream, input_names=["image"], output_names=["scores"],
                      opset_version=17, dynamic_axes=axes, dynamo=False)
    onnx.checker.check_model(onnx.load_model_from_string(stream.getvalue()))
    path = folder / (MODELS[name] + ".onnx")
    replace_bytes(path, stream.getvalue())
    return path


def build(name, force=False):
    from siege_ai_v2.gpu_bench import guard
    guard()
    import tensorrt as trt
    info = signature(name)
    folder = directory(name, info)
    manifest = folder / "manifest.json"
    if not force and manifest.is_file():
        try:
            checked(name)
            print(name, "verified cache", flush=True)
            return
        except (ValueError, KeyError, OSError):
            pass
    graph = export(name, folder)
    log = trt.Logger(trt.Logger.WARNING)
    builder = trt.Builder(log)
    if str(trt.__version__).split(".")[0] == "10":
        network = builder.create_network(
            1 << int(trt.NetworkDefinitionCreationFlag.STRONGLY_TYPED))
    else:
        network = builder.create_network()
    parser = trt.OnnxParser(network, log)
    if not parser.parse(graph.read_bytes()):
        raise RuntimeError([str(parser.get_error(i)) for i in range(parser.num_errors)])
    plans = {}
    for h, w, opt, limit, channels in SHAPES[name]:
        guard()
        config = builder.create_builder_config()
        config.set_memory_pool_limit(trt.MemoryPoolType.WORKSPACE, 256 << 20)
        config.builder_optimization_level = 3
        profile = builder.create_optimization_profile()
        shape = (channels, h, w)
        profile.set_shape("image", (1, *shape), (opt, *shape), (limit, *shape))
        config.add_optimization_profile(profile)
        started = time.monotonic()
        output = builder.build_serialized_network(network, config)
        if not output:
            raise RuntimeError(f"TensorRT build failed for {name} {shape}")
        path = plan_file(folder, h, w)
        replace_bytes(path, bytes(output))
        plans[path.name] = digest(path)
        print(name, shape, "built", path.stat().st_size, "bytes in",
              round(time.monotonic() - started, 2), "seconds", flush=True)
    replace_bytes(manifest, json.dumps(dict(info=info, graph=digest(graph), plans=plans),
                                      sort_keys=True, indent=2).encode())


def checked(name,native=None):
    info = signature(name,native)
    folder = directory(name, info)
    obj = json.loads((folder / "manifest.json").read_bytes())
    if obj["info"] != info:
        raise ValueError(f"{name} plan mismatch")
    for h, w, *_ in SHAPES[name]:
        path = plan_file(folder, h, w)
        if digest(path) != obj["plans"][path.name]:
            raise ValueError(f"{name} plan integrity failure")
    return folder


def certify(name, report, sample):
    """Record the exact plan hashes that passed the local parity fixture."""
    folder = checked(name)
    manifest = json.loads((folder / "manifest.json").read_bytes())
    passed = {}
    for h, w, *_ in SHAPES[name]:
        res = report.get(f"{name}-{w}x{h}")
        if (res and res["peaks"] > 0 and res["outliers"] == 0 and
                res["error_px"] <= 1.5 and res["score"] <= .02):
            key = plan_file(folder, h, w).name
            passed[key] = manifest["plans"][key]
    replace_bytes(folder / "accuracy.json", json.dumps({
        "sample": sample, "passed": passed, "metrics": {k:v for k,v in report.items()
                                                       if k.startswith(name+"-")}},
        sort_keys=True, indent=2).encode())


def eligible(folder, name):
    try:
        confirmed = json.loads((folder / "accuracy.json").read_bytes())["passed"]
        plans = json.loads((folder / "manifest.json").read_bytes())["plans"]
        return {(h, w) for h,w,*_ in SHAPES[name] if
                plans[plan_file(folder,h,w).name] not in COUNTEREXAMPLES and
                confirmed.get(plan_file(folder,h,w).name) == plans[plan_file(folder,h,w).name]}
    except (OSError, KeyError, ValueError, TypeError):
        return set()


class ActivationPool:
    """Share scratch memory only among strictly ordered inference contexts.

    TensorRT captures activation addresses in CUDA graphs. Reserve the
    largest required block once before any inference. Keep every graph's
    context independent and never resize a block still in use.
    """
    def __init__(self,native=None,*,limit=0):
        self.stream=torch.cuda.current_stream()
        if not self.stream.cuda_stream:
            raise RuntimeError("Shared plans require an explicit CUDA stream")
        self.native=native
        if not isinstance(limit,int) or limit<0:
            raise ValueError("Invalid activation limit")
        self.limit=limit
        if native is None:
            import tensorrt as trt
            self.log=trt.Logger(trt.Logger.ERROR)
            self.runtime=trt.Runtime(self.log)
        else:
            self.runtime=native
        self.engines={}
        self.storage=None
        self.blocks=[]

    def _owner(self):
        if torch.cuda.current_stream()!=self.stream:
            raise RuntimeError("Activation memory cannot be shared across streams")

    def reserve(self, paths):
        self._owner()
        for path in paths:
            if path in self.engines:
                continue
            engine=self.runtime.deserialize_cuda_engine(path.read_bytes())
            if engine is None:
                raise ValueError(f"Cannot load {path.name}")
            self.engines[path]=engine
        size=max((e.device_memory_size_v2 for e in self.engines.values()),default=0)
        if self.limit:
            size=min(size,self.limit)
        if size and (self.storage is None or size>self.storage.numel()):
            block=torch.empty(size,dtype=torch.uint8,device=self.stream.device)
            if block.data_ptr()%256:
                raise RuntimeError("Unaligned TensorRT workspace")
            self.storage=block
            self.blocks.append(block)

    def bind(self, path):
        self._owner()
        if path not in self.engines:
            raise ValueError("Unreserved TensorRT plan")
        engine=self.engines[path]
        if self.native is None:
            import tensorrt as trt
            context=engine.create_execution_context(trt.ExecutionContextAllocationStrategy.USER_MANAGED)
        else:
            context=engine.create(self.stream,True)
        if context is None:
            raise RuntimeError("TensorRT could not create a managed context")
        if engine.device_memory_size_v2 and self.native is not None:
            context.set_device_memory(self.storage)
        elif engine.device_memory_size_v2 and self.storage.numel()>=engine.device_memory_size_v2:
            context.set_device_memory(self.storage.data_ptr(),self.storage.numel())
        return engine,context

    def report(self):
        return dict(engines=len(self.engines),reserved=sum(x.numel() for x in self.blocks),
                    independent=sum(e.device_memory_size_v2 for e in self.engines.values()))

    def cap(self,engine,maximum):
        # Candidate split only. TensorRT must confirm actual requirements
        # for each distinct shape before it can enqueue a kernel.
        size=engine.device_memory_size_v2
        if not size or self.storage.numel()>=size:
            return maximum
        return max(1,self.storage.numel()*maximum//size)


class Plan:
    """One CUDA stream per plan owner. All tensors are resident in that stream."""
    def __init__(self, path, *, pool=None, native=None):
        self.pool=pool
        self.native=native
        self.stream = torch.cuda.current_stream()
        self.sized = None
        if pool is not None and pool.native is not native:
            raise RuntimeError("Mismatched activation runtime")
        if native is not None:
            if pool is None:
                self.engine=native.deserialize_cuda_engine(path.read_bytes())
                self.context=self.engine.create(self.stream,False)
            else:
                self.engine,self.context=pool.bind(path)
            return
        import tensorrt as trt
        if pool is None:
            self.log = trt.Logger(trt.Logger.ERROR)
            self.runtime = trt.Runtime(self.log)
            self.engine = self.runtime.deserialize_cuda_engine(path.read_bytes())
            if self.engine is None:
                raise ValueError(f"Cannot load {path.name}")
            self.context = self.engine.create_execution_context()
        else:
            self.engine,self.context=pool.bind(path)
        for key in ["image", "scores"]:
            if self.engine.get_tensor_dtype(key) != trt.float16:
                raise ValueError(f"Unexpected data type in {path.name} {key}")

    def __call__(self, x):
        if not x.is_cuda or torch.cuda.current_stream() != self.stream:
            raise RuntimeError("The engine and tensor must share the owning CUDA stream")
        x = x.half().contiguous()
        ctx = self.context
        if self.native is not None:
            return ctx.infer(x)
        if self.sized!=x.shape:
            self.sized=None
            if not ctx.set_input_shape("image", tuple(x.shape)):
                raise ValueError(tuple(x.shape))
            if (self.pool is not None and self.engine.device_memory_size_v2
                    and self.pool.storage.numel()<self.engine.device_memory_size_v2):
                memory=self.pool.storage
                needed=ctx.update_device_memory_size_for_shapes()
                if needed<=0 or needed>memory.numel():
                    raise ValueError("Inference shape exceeds its activation reservation")
                ctx.set_device_memory(memory.data_ptr(),memory.numel())
            self.sized=x.shape
        out = torch.empty(tuple(ctx.get_tensor_shape("scores")), device=x.device, dtype=x.dtype)
        if (not ctx.set_tensor_address("image", x.data_ptr()) or
                not ctx.set_tensor_address("scores", out.data_ptr()) or
                not ctx.execute_async_v3(self.stream.cuda_stream)):
            raise RuntimeError("TensorRT inference failed")
        return out


class Detector:
    def __init__(self, name, backend="auto", *, native=None, fuse_reference=False):
        self.name, self.plans, self.eager = name, {}, None
        self.native = native
        self.fuse_reference = fuse_reference
        self.pool = None
        self.backend = backend
        self.folder = None
        if backend in ("auto", "trt"):
            try:
                self.folder = checked(name,native)
            except (ImportError, OSError, ValueError, KeyError):
                if backend == "trt" or native is not None:
                    raise
        self.approved = eligible(self.folder, name) if self.folder and backend == "auto" else set()
        self.certified = {}
        if self.folder and backend=="auto":
            profiles={s[:2]:s[3] for s in SHAPES[name]}
            for (key,h,w),(folder,path,split) in getattr(native,"certified",{}).items():
                if key!=name:
                    continue
                if (self.folder.name!=folder or not 1<=split<=profiles.get((h,w),0)
                        or digest(path) in COUNTEREXAMPLES):
                    raise ValueError(f"{name} incompatible optimized profile")
                self.certified[h,w]=(path,split)
                self.approved.add((h,w))
        self.device = "cpu" if backend == "cpu" or not torch.cuda.is_available() else "cuda"
        self.dtype = torch.half if self.device == "cuda" else torch.float32

    def isolated(self):
        """Share immutable model weights only, never a dynamic plan context."""
        from copy import copy
        other=copy(self)
        other.plans={}
        return other

    def _plan_path(self,size):
        if size in self.certified:
            return self.certified[size][0]
        return plan_file(self.folder,*size)

    def permitted_plans(self, grid, *, contact_feet=False):
        if self.folder:
            for h,w,*_ in SHAPES[self.name]:
                if (self.name in ("ball","dark") and (h,w) not in (grid,(160,160))
                        or self.name=="players" and h!=540 and not contact_feet):
                    continue
                if self.backend=="trt" or (h,w) in self.approved:
                    yield self._plan_path((h,w))

    def __call__(self, batch):
        size = tuple(batch.shape[-2:])
        limits = {s[:2]: s[3] for s in SHAPES[self.name]}
        if self.folder and size in limits and (self.backend == "trt" or size in self.approved):
            if size not in self.plans:
                self.plans[size] = Plan(self._plan_path(size),pool=self.pool,native=self.native)
            plan = self.plans[size]
            cap=self.pool.cap(plan.engine,limits[size]) if self.pool is not None else limits[size]
            if size in self.certified:
                split=self.certified[size][1]
                if cap<split:
                    raise ValueError("Detector reservation smaller than the validated split")
                cap=split
            if len(batch) > cap:
                return torch.cat([plan(b) for b in batch.split(cap)])
            return plan(batch)
        if self.backend == "trt":
            raise ValueError(f"No {self.name} profile for {size}")
        if self.eager is None:
            self.eager = reference(self.name, self.device)
            if self.fuse_reference and self.device=="cuda":
                from .pointwise import Inference
                self.eager=Inference(self.eager)
        x=batch.to(device=self.device,dtype=self.dtype).contiguous(memory_format=torch.channels_last)
        # Match the grouping of the reference panel. cuDNN can choose
        # different convolution arithmetic at different batch sizes.
        if self.fuse_reference and self.device=="cuda" and len(x)>4:
            return torch.cat([self.eager(part) for part in x.split(4)])
        return self.eager(x)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("build", "check"))
    cli.add_argument("--models", nargs="+", choices=list(MODELS),
                     default=[k for k in MODELS if k != "ocr"])
    cli.add_argument("--force", action="store_true")
    args = cli.parse_args()
    for model_name in args.models:
        if args.action == "build":
            build(model_name, args.force)
        else:
            print(checked(model_name))
