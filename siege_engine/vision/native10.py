"""Checked TensorRT 10 C ABI for the Python 3.14 inference worker.

Only the read-only, prebuilt plan loader is exposed. Plan building and the
reference parity suite remain in the isolated 10.x build environment.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import os
from threading import RLock
import weakref

import torch

from .trt_runtime import ROOT,digest


CORE_SHA="d952ff9cfc9d6a0f7f545fdc38a2122eda3de1042658e6973d96bad93d280510"


def _pin(root,relative,expected):
    root=Path(root).resolve(strict=True)
    file=(root/relative).resolve(strict=True)
    if not file.is_relative_to(root) or not file.is_file() or digest(file)!=expected:
        raise ValueError(f"Unverified inference library {Path(relative).name}")
    return file


class Native:
    """One explicitly loaded, versioned library shared by the process."""

    version="10.16.1.11"

    def __init__(self,root,bridge_sha,*,runtime=None):
        if os.name!="nt" or C.sizeof(C.c_void_p)!=8:
            raise OSError("The inference bridge needs a 64-bit Windows worker")
        bridge=_pin(root,"studio_trt10.dll",bridge_sha)
        runtime=runtime or ROOT/"siege-studio/runtime/v3-trt10/Lib/site-packages/tensorrt_libs"
        core=_pin(runtime,"nvinfer_10.dll",CORE_SHA)
        # Restrict dependency lookup to the verified library directory and
        # Windows' application, system and explicitly registered CUDA paths.
        self.core=C.WinDLL(str(core),winmode=0x1100)
        self.lib=C.CDLL(str(bridge),winmode=0x1100)
        self.sha=bridge_sha
        P,I,J=C.c_void_p,C.c_int32,C.c_int64

        def fn(key,result,*args):
            f=getattr(self.lib,"studio_"+key)
            f.restype=result
            f.argtypes=args
            return f

        self.abi=fn("abi",I)()
        if (self.abi not in (1,2) or fn("trt",I)()!=101601 or fn("build",I)()!=11):
            raise RuntimeError("Unexpected TensorRT inference ABI")
        self.error=fn("error",C.c_char_p)
        self.load=fn("load",P,C.c_char_p,J)
        self.unload=fn("unload",None,P)
        self.required=fn("required",J,P)
        self.context=fn("context",P,P,I,P)
        self.release=fn("release",None,P)
        self.workspace=fn("workspace",I,P,P,J)
        self.shape=fn("shape",I,P,I,I,I,I,C.POINTER(J))
        self.run=fn("run",I,P,P,P,P)
        self.handles=Handles()

    def check(self,value,label):
        if not value:
            message=(self.error() or b"").decode("utf-8","replace")
            raise RuntimeError(f"TensorRT 10 {label} failed ({message[:384]})")
        return value

    def deserialize_cuda_engine(self,raw):
        if self.handles.closed:
            raise RuntimeError("Inference runtime has been closed")
        return Engine(self,raw)

    def close(self):
        """The owner must drain all inference streams before retiring the runtime."""
        self.handles.close()


class Handles:
    """Keep factories alive until every execution context has been freed.

    An interrupted frame retains a traceback that can make the detector,
    its contexts and its engines unreachable in the same GC cycle. A plain
    attribute on Context does not order weak callbacks in that case. The
    callback itself owns the parent and the actual activation allocation.
    No callback may refer back to its own Python wrapper.
    """
    def __init__(self):
        self.engines={}
        self.contexts={}
        self.lock=RLock()
        self.closed=False

    def register(self,owner,handle,dispose,*,parents=()):
        group=self.contexts if parents else self.engines
        with self.lock:
            if self.closed or handle in group:
                raise RuntimeError("Invalid inference handle lifetime")
            token=weakref.finalize(owner,self._retire,group,handle,dispose,parents)
            group[handle]=token
            return token

    def _retire(self,group,handle,dispose,parents):
        with self.lock:
            dispose(handle)
            del group[handle]

    def close(self):
        with self.lock:
            self.closed=True
            for group in (self.contexts,self.engines):
                for token in tuple(group.values()):
                    token()
                if group:
                    raise RuntimeError("Inference handles did not retire cleanly")


class Engine:
    def __init__(self,api,raw):
        self.api=api
        self.handle=api.check(api.load(raw,len(raw)),"deserialization")
        self.finalize=api.handles.register(self,self.handle,api.unload)
        self.device_memory_size_v2=api.required(self.handle)
        if not 0<=self.device_memory_size_v2<=4*(1<<30):
            raise ValueError("Invalid activation requirement")

    def create(self,stream,managed):
        if not self.finalize.alive or self.api.handles.closed:
            raise RuntimeError("Inference engine has been closed")
        return Context(self,stream,managed)


class Context:
    def __init__(self,engine,stream,managed):
        self.engine=engine
        self.stream=stream
        api=self.api=engine.api
        self.handle=api.check(api.context(engine.handle,int(managed),stream.cuda_stream),"context")
        self.storage=[]
        self.finalize=api.handles.register(self,self.handle,api.release,
                                          parents=(engine,stream,self.storage))
        self.dims=(C.c_int64*8)()
        self.previous=None

    def set_device_memory(self,allocation):
        if not self.finalize.alive:
            raise RuntimeError("Inference context has been closed")
        ptr,size=allocation.data_ptr(),allocation.numel()
        if size<self.engine.device_memory_size_v2 and self.api.abi<2:
            raise RuntimeError("The activation cap requires the shape-checked inference ABI")
        self.api.check(self.api.workspace(self.handle,ptr,size),"activation buffer")
        self.storage.append(allocation)

    def infer(self,x):
        if not self.finalize.alive:
            raise RuntimeError("Inference context has been closed")
        if (x.ndim!=4 or x.dtype!=torch.float16 or not x.is_contiguous() or not x.is_cuda
                or x.device!=self.stream.device or torch.cuda.current_stream()!=self.stream):
            raise ValueError("Invalid GPU tensor or inference stream")
        if x.shape!=self.previous:
            api=self.api
            self.previous=None
            n=api.check(api.shape(self.handle,*x.shape,self.dims),"input dimensions")
            self.output=tuple(self.dims[:n])
            self.previous=x.shape
        y=torch.empty(self.output,device=x.device,dtype=x.dtype)
        self.api.check(self.api.run(self.handle,x.data_ptr(),y.data_ptr(),self.stream.cuda_stream),
                       "enqueue")
        return y
