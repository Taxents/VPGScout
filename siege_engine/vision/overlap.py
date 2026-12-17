"""Bounded decode and pitch-line workers for one extractor.

The decoder stream owns its device allocations. Only an owned, stacked
batch crosses the thread boundary. Enqueuing the current transfer before
inference allows the next compressed frames to be decoded during inference.
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from collections import deque
from contextlib import contextmanager, closing

import cv2
import numpy as np


class SlabTransfer:
    """Write unambiguous decoder batches straight into the active display slab.

    The reader retains four samples for reordering and one for the clock
    vote. Reserve each destination once, before the next SDK call. Samples
    near a clock correction, in the previous halo or beyond this slab take
    the ordinary ownership path. Selection, PTS and missing-frame handling
    therefore stay with the same reader as in the unfused implementation.
    """
    def __init__(self):
        self.slab = None
        self.next = 0
        self.staged = 0
        self.copied = 0

    def begin(self, slab, base):
        self.slab = slab
        self.base = base
        self.next = max(self.next, base+(16 if base >= 0 else 0))

    def consumed(self, tick):
        self.next = max(self.next, tick+1)

    def pack(self, src, first, hz, stamps, tensors, *, space=None):
        import torch
        if self.slab is None or not len(tensors) or len(tensors) != len(stamps):
            raise ValueError("Invalid decode transfer")
        # A previous clock choice can only move the nearest cell when
        # the timing error is at least .42 exposures (see grid_tick).
        ticks = [src.tick(pts, hz, first) for pts in stamps]
        stable = [(i >= self.next and i < self.base+len(self.slab) and
                   abs((p-first)*hz*src.time_num-i*src.time_den)*100 < 42*src.time_den)
                  for i,p in zip(ticks, stamps, strict=True)]
        if space is not None:
            from .nv12 import scatter_rgb
            native=[]
            for index,ok in zip(ticks,stable,strict=True):
                if ok and index>=self.next:
                    native.append(self.slab[index-self.base])
                    self.next=index+1
                    self.staged+=1
                else:
                    native.append(torch.empty_like(self.slab[0],memory_format=torch.contiguous_format))
                    self.copied+=1
            scatter_rgb(tensors,native,space)
            return native
        if any(t.shape != self.slab.shape[1:] or t.dtype != self.slab.dtype or
               t.device != self.slab.device for t in tensors):
            raise ValueError("Decoder changed the display format")
        output = []
        lo = 0
        while lo < len(ticks):
            start = ticks[lo]
            use = stable[lo] and start >= self.next
            hi = lo+1
            if use:
                while hi < len(ticks) and stable[hi] and ticks[hi] == start+hi-lo:
                    hi += 1
                dest = self.slab[start-self.base:start-self.base+hi-lo]
                torch.stack(tensors[lo:hi], out=dest)
                self.next = start+hi-lo
                self.staged += hi-lo
            else:
                while hi < len(ticks) and not stable[hi]:
                    hi += 1
                # The spill length changes with fractional frame rates.
                # Per-frame ownership prevents a whole range of differently
                # sized transient segments from accumulating in the allocator.
                output.extend(t.clone(memory_format=torch.contiguous_format) for t in tensors[lo:hi])
                self.copied += hi-lo
            if use:
                output.extend(dest.unbind())
            lo = hi
        return output


class FrameRing:
    """Two owned display slabs. One producer, one consumer, one batch ahead.

    The producer writes each new frame directly to its eventual offset.
    Preserve the sixteen positions shared by adjacent windows, including
    the separate validity information for a missing exposure. Neither
    stream can write a slab until its preceding inference has retired.
    """
    def __init__(self,batch):
        self.batch=batch
        self.storage=[None,None]
        self.events=[None,None]
        self.in_use=[None,None]
        self.last=None
        self.next=0

    def take(self,tick,count,height,width,device):
        import torch
        if tick!=self.next or not 1<=count<=self.batch:
            raise ValueError("Invalid decode ring schedule")
        i=(tick//self.batch)%2
        if self.in_use[i] is not None:
            raise RuntimeError("Display slab has not retired")
        if self.storage[i] is None:
            self.storage[i]=torch.empty((5*self.batch+16,height,width,3),device=device,dtype=torch.uint8)
        slab=self.storage[i][:5*count+16]
        if self.events[i] is not None:
            torch.cuda.current_stream(slab.device).wait_event(self.events[i])
        if self.last is not None:
            slab[:16].copy_(self.last[-16:])
        self.in_use[i]=tick
        self.next=tick+count
        self.last=slab
        return slab

    def retire(self,tick,stream):
        i=(tick//self.batch)%2
        if self.in_use[i]!=tick:
            raise RuntimeError("Display slabs retired out of sequence")
        self.events[i]=None if stream is None else stream.record_event()
        self.in_use[i]=None


@contextmanager
def prefetch(reader, stream, check, *, ring=None):
    """Keep one batch pending, including when a consumer exits early.

    All generator operations, including close on cancellation, run on the
    same producer thread and CUDA stream. There is no unbounded input queue.
    """
    if stream is None:
        with closing(reader):
            if ring is None:
                yield reader
            else:
                def single():
                    for batch in reader:
                        yield batch
                        ring.retire(batch[0],None)
                with closing(single()) as batches:
                    yield batches
        return
    import torch
    consumer = torch.cuda.current_stream()

    def produce(final=False):
        with torch.inference_mode(), torch.cuda.stream(stream):
            if final:
                reader.close()
                stream.synchronize()
                return
            batch = next(reader, None)
            if batch is not None:
                return batch, stream.record_event()

    def iterate(pool):
        future = pool.submit(produce)
        while True:
            check()
            try:
                item = future.result(timeout=.25)
            except FutureTimeout:
                if future.done():
                    item = future.result()
                else:
                    continue
            if item is None:
                return
            batch, ready = item
            consumer.wait_event(ready)
            batch[2].record_stream(consumer)
            if len(batch)>4:
                for image in batch[4].values():
                    image.record_stream(consumer)
            future = pool.submit(produce)
            yield batch
            if ring is not None:
                ring.retire(batch[0],consumer)
            del batch, item

    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="video-frames") as pool:
        try:
            with closing(iterate(pool)) as rows:
                yield rows
        finally:
            pool.submit(produce, True).result()


def _lines(masks,distinct=False):
    if masks.dtype==np.int32:
        from .markings import unpack
        masks=unpack(masks)
    rows = np.zeros((len(masks),24,4), np.int16)
    for row, mask in zip(rows, masks, strict=True):
        lines = cv2.HoughLinesP(mask, 1, np.pi/180, 40, minLineLength=65, maxLineGap=8)
        if lines is not None:
            if distinct and len(lines)>len(row):
                from .line_selection import shortlist
                lines=shortlist(lines)
            n = min(len(lines), len(row))
            row[:n] = lines[:n].reshape(n,4)
    return rows


class PitchLines:
    """Run the exact CPU marking test for each requested frame, in order."""
    def __init__(self, bank, check, *, distinct=False):
        self.bank = bank
        self.distinct = distinct
        self.check = check
        self.pending = deque()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pitch-lines")

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        try:
            if kind is None:
                while self.pending:
                    self._commit()
        finally:
            self.worker.shutdown(wait=True, cancel_futures=True)

    def _commit(self):
        self.check()
        indices, job = self.pending.popleft()
        self.bank[indices] = job.result()

    def add(self, indices, masks):
        if len(self.pending) >= 3:
            self._commit()
        self.pending.append((indices, self.worker.submit(_lines, masks, self.distinct)))
