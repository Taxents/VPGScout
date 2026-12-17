"""Sample WDDM process allocations independently of PyTorch and TensorRT.

GPU Process Memory includes context, shared resources and decoder allocations.
The samples are a lower bound on transient peaks. An unavailable counter is
reported explicitly and can never count as a zero-byte pass.
"""
from __future__ import annotations

import ctypes as C
import os
import threading
import time


class _CounterValue(C.Structure):
    _fields_ = [("status",C.c_uint32), ("bytes",C.c_int64)]


class _Item(C.Structure):
    _fields_ = [("name",C.c_wchar_p), ("value",_CounterValue)]


def _pid_total(items, pid):
    prefix = f"pid_{pid}_luid_"
    found = [i.value.bytes for i in items if i.name and i.name.lower().startswith(prefix)
             and i.value.status in (0,1) and i.value.bytes >= 0]
    return sum(found) if found else None


class _MemoryCounters:
    def __init__(self):
        if os.name!="nt":
            raise OSError("GPU process counters require WDDM")
        self.lib = C.WinDLL("pdh.dll",winmode=0x800)
        self.query = C.c_void_p()
        u32 = C.c_uint32
        handle = C.c_void_p

        def function(name,*args):
            f = getattr(self.lib,name)
            f.argtypes = args
            f.restype = u32
            return f

        self.close_query = function("PdhCloseQuery",handle)
        self.collect = function("PdhCollectQueryData",handle)
        self.fetch = function("PdhGetFormattedCounterArrayW",handle,u32,C.POINTER(u32),
                              C.POINTER(u32),C.c_void_p)
        add = function("PdhAddEnglishCounterW",handle,C.c_wchar_p,C.c_size_t,C.POINTER(handle))
        create = function("PdhOpenQueryW",C.c_wchar_p,C.c_size_t,C.POINTER(handle))
        self._check(create(None,0,C.byref(self.query)))
        self.counters = []
        try:
            for name in ("Dedicated Usage","Shared Usage"):
                counter = handle()
                path = "\\GPU Process Memory(*)\\"+name
                self._check(add(self.query,path,0,C.byref(counter)))
                self.counters.append(counter)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.query.value:
            self.close_query(self.query)
            self.query.value=None

    @staticmethod
    def _check(status):
        if status:
            raise OSError(f"PDH status {status:08x}")

    def _bytes(self, counter, pid):
        size = C.c_uint32(0)
        count = C.c_uint32(0)
        for _ in range(3):
            capacity = size.value
            buffer = C.create_string_buffer(capacity) if capacity else None
            # PDH_FMT_LARGE. Windows can add or remove a GPU process between reads.
            result = self.fetch(counter,0x400,C.byref(size),C.byref(count),buffer)
            if result==0x800007d2:  # PDH_MORE_DATA
                if size.value<=capacity:
                    size.value=0
                if size.value > 16*1024*1024:
                    raise OSError("Invalid PDH allocation")
                continue
            self._check(result)
            if count.value and count.value*C.sizeof(_Item)<=capacity:
                return _pid_total((_Item*count.value).from_buffer(buffer),pid)
            break
        return None

    def sample(self,pid):
        self._check(self.collect(self.query))
        return tuple(self._bytes(counter,pid) for counter in self.counters)


class MemoryMeter:
    """Optional validated interval sampler. Never load CUDA in the sampling thread."""

    def __init__(self,interval=.1):
        self.samples=[]
        self.interval=interval
        self.stop=threading.Event()
        self.start=time.monotonic()
        self.pid=os.getpid()
        self.error=None
        self.thread=threading.Thread(target=self._run,name="wddm-memory",daemon=True)

    def _run(self):
        try:
            meter=_MemoryCounters()
            try:
                while True:
                    dedicated,shared=meter.sample(self.pid)
                    if dedicated is not None and shared is not None:
                        self.samples.append((round(time.monotonic()-self.start,4),dedicated,shared))
                    if self.stop.wait(self.interval):
                        break
            finally:
                meter.close()
        except (OSError,ValueError,AttributeError) as exc:
            self.error=str(exc)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self,*args):
        self.stop.set()
        self.thread.join()

    def report(self):
        return dict(error=self.error,period_s=self.interval,count=len(self.samples),
                    peak_dedicated=max((r[1] for r in self.samples),default=None),
                    peak_shared=max((r[2] for r in self.samples),default=None),samples=self.samples)


def snapshot():
    """Diagnose retained storage after a job, outside the timed interval."""
    import gc
    import torch

    def totals():
        return [torch.cuda.memory_allocated(),torch.cuda.memory_reserved()]

    def segments():
        pools={}
        for item in torch.cuda.memory_snapshot():
            pid=item.get("segment_pool_id",(0,0))
            key=str(pid)
            row=pools.setdefault(key,dict(reserved=0,active=0,segments=0))
            row["segments"]+=1
            row["reserved"]+=item["total_size"]
            row["active"]+=item["active_size"]
        return pools

    torch.cuda.synchronize()
    before=totals()
    peak=torch.cuda.max_memory_allocated()
    report=segments()
    recycled=gc.collect()
    after=totals()
    torch.cuda.empty_cache()
    return dict(before=before,after=after,trim=totals(),gc=recycled,peak=peak,
                pools=report,retained=segments())
