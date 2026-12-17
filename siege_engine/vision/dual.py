"""Cooperate on one recording at verified, independently decodable H.264 boundaries.

NVDEC and eight CPU decoder threads each process whole IDR groups. The
software path stages NV12 in a short ring. Both feed a single presentation
clock so the four real interleaved ball exposures remain available for
every 6 Hz player observation. Nothing synthesizes a missing timestamp.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from queue import Empty, Queue
import re
from threading import Event

import av
import numpy as np


@dataclass(frozen=True)
class Schedule:
    clock: tuple[int,...]
    host: frozenset[int]
    groups: int
    every: int

    def summary(self):
        return dict(frames=len(self.clock),cpu=len(self.host),nv=len(self.clock)-len(self.host),
                    sections=self.groups,every=self.every)


def _units(data,length):
    """NAL units for ISO length-delimited AVC or transport-stream Annex B."""
    if length:
        offset=0
        while offset<len(data):
            if offset+length>len(data):
                raise ValueError("Truncated AVC length")
            size=int.from_bytes(data[offset:offset+length],"big")
            offset+=length
            if not 0<size<=len(data)-offset:
                raise ValueError("Invalid AVC unit")
            yield data[offset:offset+size]
            offset+=size
    else:
        for unit in re.split(b"\0\0(?:\0)?\1",data)[1:]:
            if unit:
                yield unit


def _idr(raw,length,parameters):
    """Reject open GOPs, mixed slices and parameter changes."""
    found=False
    config={}
    try:
        for unit in _units(raw,length):
            kind=unit[0]&31
            if kind in (1,2,3,4):
                return False
            if kind==5:
                found=True
            if kind in (7,8):
                if kind in config and unit!=config[kind]:
                    return False
                config[kind]=unit
    except ValueError:
        return False
    if not found or (not length and (7 not in config or 8 not in config)):
        return False
    if parameters and parameters!=config:
        return False
    parameters.update(config)
    return True


def schedule(src,pulse,*,every=3):
    """Packet-only probe. Unsupported streams retain the ordinary full reader."""
    if not 2<=every<=12:
        raise ValueError("Invalid decoder share")
    if (src.codec!="h264" or not 29*src.rate_den<=src.rate_num<=31*src.rate_den
            or (src.height,src.width) not in ((540,960),(720,1280))
            or src.seconds>1800):
        return
    groups=[]
    config={}
    with av.open(str(src.path),options={"protocol_whitelist":"file"}) as c:
        v=c.streams[src.stream]
        ctx=v.codec_context
        if ctx.pix_fmt!="yuv420p" or ctx.color_range not in (0,1) or ctx.colorspace not in (1,2):
            return
        extra=ctx.extradata or b""
        length=((extra[4]&3)+1) if len(extra)>5 and extra[0]==1 else 0
        for i,p in enumerate(c.demux(v)):
            if not i%512:
                pulse()
            if not p.size:
                continue
            if p.pts is None or i>65000:
                return
            if p.is_keyframe:
                if not _idr(bytes(p),length,config):
                    return
                groups.append([])
            if not groups or len(groups[-1])>=300:
                return
            groups[-1].append(int(p.pts))
    if len(groups)<every:
        return
    clock=[]
    host=set()
    for i,group in enumerate(groups):
        if (not group or group[0]!=min(group) or len(set(group))!=len(group)
                or (clock and group[0]<=clock[-1])):
            return
        clock.extend(sorted(group))
        if (i+1)%every==0:
            host.update(group)
    return Schedule(tuple(clock),frozenset(host),len(groups),every)


def _software(src,timestamps,first,end,abort):
    with av.open(str(src.path),options={"protocol_whitelist":"file"}) as c:
        v=c.streams[src.stream]
        v.codec_context.thread_count=8
        v.codec_context.thread_type="AUTO"
        for packet in c.demux(v):
            if abort.is_set():
                return
            if packet.size and packet.pts not in timestamps:
                continue
            for image in packet.decode():
                if image.pts is None or image.pts not in timestamps:
                    raise ValueError("Unexpected CPU decoder clock")
                if image.pts>=end:
                    return
                if image.pts>=first:
                    yield int(image.pts),image


def _nv12(image,dest):
    """Pack planar AV frames directly into the pinned, interleaved UV layout."""
    h,w=image.height,image.width
    if (image.format.name!="yuv420p" or image.is_corrupt or len(image.planes)!=3
            or dest.dtype!=np.uint8 or dest.shape!=(h*3//2,w) or w%2 or h%2):
        raise ValueError("Invalid CPU decoder planes")
    for plane,output in zip(image.planes,(dest[:h],dest[h:,::2],dest[h:,1::2]),strict=True):
        if (plane.height,plane.width)!=output.shape or plane.line_size<plane.width:
            raise ValueError("CPU decoder plane format changed")
        output[:]=np.ndarray(output.shape,np.uint8,buffer=plane,strides=(plane.line_size,1))


def cpu(src,timestamps,first,end,space,pulse,*,capacity=5,batch=12):
    """Bounded DMA and explicit retirement on the reader's owning CUDA stream."""
    import torch
    from .nv12 import rgb
    if not 1<=capacity<=8 or not 1<=batch<=16:
        raise ValueError("Invalid feeder capacity")
    consumer=torch.cuda.current_stream()
    if not consumer.cuda_stream:
        raise ValueError("An explicit decode stream is required")
    upload=torch.cuda.Stream(device=consumer.device)
    shape=(capacity,batch,src.height*3//2,src.width)
    staging=torch.empty(shape,dtype=torch.uint8,pin_memory=True)
    arrays=staging.numpy()
    with torch.cuda.stream(upload):
        device=torch.empty(shape,dtype=torch.uint8,device=consumer.device)
    abort=Event()
    free,ready=Queue(),Queue()
    for i in range(capacity):
        free.put((i,None,None))

    def produce():
        try:
            with (torch.inference_mode(),torch.cuda.stream(upload),
                  closing(_software(src,timestamps,first,end,abort)) as frames):
                while not abort.is_set():
                    try:
                        slot,arrived,retired=free.get(timeout=.1)
                    except Empty:
                        continue
                    if arrived is not None:
                        # The host may not overwrite a pinned range until the
                        # preceding host-to-device copy has actually finished.
                        arrived.synchronize()
                        upload.wait_event(retired)
                    times=[]
                    for dest in arrays[slot]:
                        sample=next(frames,None)
                        if sample is None:
                            break
                        stamp,image=sample
                        _nv12(image,dest)
                        times.append(stamp)
                    if times:
                        device[slot,:len(times)].copy_(staging[slot,:len(times)],non_blocking=True)
                        ready.put((slot,times,upload.record_event()))
                    if len(times)<batch:
                        break
        except BaseException as exc:
            ready.put(exc)
        finally:
            ready.put(None)

    with ThreadPoolExecutor(max_workers=1,thread_name_prefix="nv12") as worker:
        task=worker.submit(produce)
        try:
            while True:
                try:
                    item=ready.get(timeout=.15)
                except Empty:
                    pulse()
                    continue
                if item is None:
                    return
                if isinstance(item,BaseException):
                    raise item
                slot,times,arrived=item
                consumer.wait_event(arrived)
                for i,stamp in enumerate(times):
                    yield stamp,rgb(device[slot,i],space)
                free.put((slot,arrived,consumer.record_event()))
        finally:
            abort.set()
            task.result()
            consumer.synchronize()
            upload.synchronize()


def merge(plan,hardware,software,first,end):
    """One exact clock ledger. Any omitted, reordered or extra sample fails."""
    for expected in plan.clock:
        if expected<first:
            continue
        if expected>=end:
            break
        reader=software if expected in plan.host else hardware
        sample=next(reader,None)
        if sample is None or sample[0]!=expected:
            raise ValueError("Dual decoder lost presentation alignment")
        yield sample
    if next(hardware,None) is not None or next(software,None) is not None:
        raise ValueError("Unaccounted dual decoder output")


def read(src,first,end,hz,pulse,*,every=3,telemetry=None):
    """Fallback is allowed before accepting the first measurement only."""
    from . import decoder,nv12
    plan=schedule(src,pulse,every=every) if hz==30 else None
    if plan is None:
        if telemetry is not None:
            telemetry.update(selected="threaded")
        yield from decoder._threaded(src,first,end,hz=hz)
        return
    if telemetry is not None:
        telemetry.update(selected="dual",**plan.summary())
    space=nv12.matrix(src)
    # Restrict both readers to the same half-open PTS range, including
    # subframes needed by the downstream nearest-exposure vote.
    with (closing(decoder._nv(src,first,end,skip=plan.host)) as hardware,
          closing(cpu(src,plan.host,first,end,space,pulse)) as software):
        yield from merge(plan,hardware,software,first,end)
