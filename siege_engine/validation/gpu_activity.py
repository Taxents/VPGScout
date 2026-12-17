"""CUPTI validation receipt. Only loaded by the explicit benchmark switch.

Count the union of measured device intervals. Capture runs have instrumentation
overhead, so report cold wall time separately with instrumentation switched off.
CUPTI measures issued CUDA work, excluding the fixed-function video decoder.
"""
from __future__ import annotations

import ctypes as c
import hashlib
from pathlib import Path
import sys


class _Stats(c.Structure):
    _fields_ = [(name, c.c_uint64*3) for name in ("count", "elapsed", "busy")] + [
        (name, c.c_uint64) for name in (
            "union_ns", "first", "last", "host_to_device", "device_to_host",
            "device_to_device", "invalid", "dropped", "errors")]


def _check(code):
    if code:
        raise RuntimeError(f"CUPTI activity recorder failed ({code})")


def _digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file,"sha256").hexdigest()


_ACTIVE = None


class Activity:
    """One trace per process. Keep the provider and callbacks alive until exit."""
    def __init__(self, base: Path, expected_hash: str):
        import torch
        if sys.platform != "win32" or torch.version.cuda != "12.8":
            raise ValueError("The validation recorder requires Windows and Torch CUDA 12.8")
        library = base/"profiling10"/"gpu_activity.dll"
        if (_digest(library) != expected_hash.lower() or library.resolve().parent
                != base.resolve()/"profiling10"):
            raise ValueError("GPU activity recorder checksum mismatch")
        provider = Path(torch.__file__).resolve().parent/"lib"/"cupti64_2025.1.1.dll"
        if _digest(provider) != "d026870a2c503d1b6e38a793170823ceca83d776f9b887f63fb0bb5c93d5c525":
            raise ValueError("Unknown version of the CUPTI runtime")
        self.lib = c.CDLL(str(library.resolve()))
        self.cupti = c.WinDLL(str(provider))
        self.lib.begin_activity.argtypes = [c.c_void_p]
        self.lib.end_activity.argtypes = [c.POINTER(_Stats),c.c_size_t]
        self.callback = c.CFUNCTYPE(None,c.c_char_p,c.c_uint64,c.c_uint64)
        self.lib.activity_families.argtypes = [self.callback]
        self.lib.activity_families.restype = None
        self.summary = {}
        self.hash = expected_hash.lower()

    def __enter__(self):
        global _ACTIVE
        import torch
        if _ACTIVE is not None:
            raise RuntimeError("Only one CUDA trace is supported per process")
        _ACTIVE = self
        torch.cuda.synchronize()
        _check(self.lib.begin_activity(self.cupti._handle))
        return self

    def __exit__(self, typ, val, tb):
        import torch
        torch.cuda.synchronize()
        result = _Stats()
        _check(self.lib.end_activity(c.byref(result),c.sizeof(result)))
        if typ is not None:
            return
        if result.invalid or result.dropped or result.errors or not result.count[0]:
            raise RuntimeError(f"Incomplete CUDA trace. Invalid {result.invalid}, "
                               f"dropped {result.dropped}, errors {result.errors}, "
                               f"kernels {result.count[0]}")
        span = result.last-result.first
        if not (0 < result.busy[0] <= result.union_ns <= span and
                result.union_ns <= sum(result.busy) <= sum(result.elapsed)):
            raise ValueError("Corrupt CUDA intervals")

        def seconds(ns):
            return round(ns/1.e9,8)

        families = []
        @self.callback
        def add(name,count,elapsed):
            families.append(dict(name=name.decode("ascii","replace")[:240],
                                 count=count,sum_s=seconds(elapsed)))
        self.lib.activity_families(add)
        self.summary = dict(recorder_sha256=self.hash, cuda_union_s=seconds(result.union_ns),
                            activity_span_s=seconds(span), dropped=result.dropped,
                            copies_bytes=dict(h2d=result.host_to_device,d2h=result.device_to_host,
                                              d2d=result.device_to_device),
                            activities={k:dict(count=result.count[i],sum_s=seconds(result.elapsed[i]),
                                               busy_s=seconds(result.busy[i]))
                                        for i,k in enumerate(("kernel","copy","memset"))},
                            hot=sorted(families,key=lambda x:-x["sum_s"])[:50])
