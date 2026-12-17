"""Presentation-clock readers for local recordings and verified cached VOD ranges.

Times in a Source are integers in the stream time base. Selection rounds each
decoded presentation timestamp onto the requested grid independently, so 59.94,
variable frame rate and late first frames do not accumulate drift. Gaps remain
gaps. The selected frame retains its original PTS.
"""
from __future__ import annotations

import hashlib
import itertools
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import json
import time

import av


def nearest(n, d):
    return (2 * n + d) // (2 * d)


@dataclass(frozen=True)
class Source:
    path: Path
    stream: int
    width: int
    height: int
    time_num: int
    time_den: int
    first: int
    end: int
    rate_num: int
    rate_den: int
    codec: str

    def timestamp(self, second):
        t = Fraction(str(second))
        return self.first + nearest(t.numerator * self.time_den, t.denominator * self.time_num)

    def microseconds(self, pts):
        return nearest(pts * self.time_num * 1_000_000, self.time_den)

    def tick(self, pts, rate=30, origin=None):
        return nearest((pts - (self.first if origin is None else origin)) * rate * self.time_num,
                       self.time_den)

    @property
    def seconds(self):
        return (self.end - self.first) * self.time_num / self.time_den


@dataclass(slots=True)
class Frame:
    tick: int
    pts: int
    rgb: object
    layout: str = "rgb"


def inspect(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in (
            ".mp4", ".mov", ".mkv", ".m4v", ".ts", ".webm", ".m2ts"):
        raise ValueError("Expected a local recording")
    with av.open(str(path), options={"protocol_whitelist": "file"}) as c:
        if not c.streams.video:
            raise ValueError("Recording contains no video stream")
        s = c.streams.video[0]
        tb = s.time_base
        if not tb or tb <= 0:
            raise ValueError("No usable presentation time base")
        rate = s.average_rate or s.base_rate or s.guessed_rate
        if not rate or rate <= 0 or rate > 300:
            raise ValueError("No reliable source rate")
        start = s.start_time
        if start is None:
            start = next((p.pts for p in c.demux(s) if p.pts is not None), None)
        if start is None:
            raise ValueError("Missing video timestamps")
        duration = s.duration or round((c.duration or 0) / (av.time_base * tb))
        if duration <= 0:
            raise ValueError("Cannot establish stream duration")
        ctx = s.codec_context
        if not (160 <= ctx.width <= 8192 and 90 <= ctx.height <= 4320):
            raise ValueError("Unsupported recording size")
        return Source(path, s.index, ctx.width, ctx.height, tb.numerator, tb.denominator,
                      start, start + duration, rate.numerator, rate.denominator, ctx.name)


def fingerprint(src, pulse=lambda: None):
    before = src.path.stat()
    h = hashlib.sha256()
    with src.path.open("rb") as f:
        while chunk := f.read(4 << 20):
            h.update(chunk)
            pulse()
    after = src.path.stat()
    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
        raise OSError("Source changed during indexing")
    return h.hexdigest()


def keyframes(src, thumbnails=False, pulse=lambda: None):
    """Scan only video packets, optionally decode intra pictures for VOD search."""
    import cv2
    with av.open(str(src.path), options={"protocol_whitelist": "file"}) as c:
        s = c.streams[src.stream]
        s.codec_context.skip_frame = "NONKEY"
        for i, packet in enumerate(c.demux(s)):
            if i % 600 == 0:
                pulse()
            if packet.is_keyframe and packet.pts is not None:
                if not thumbnails:
                    yield int(packet.pts), i, None
                    continue
            if thumbnails:
                for image in packet.decode():
                    if image.pts is not None and image.key_frame:
                        yield int(image.pts), i, cv2.resize(
                            image.to_ndarray(format="bgr24"), (480, 270), interpolation=cv2.INTER_AREA)


def save_segment(c, src, mid, start, end, sha, boundaries, *, camera="pending",
                 layout=None, source_type="local_file", source_key=None, score=None):
    if start < src.first or end <= start or end > src.end:
        raise ValueError("Invalid source range")
    if len(sha) != 64:
        raise ValueError("Missing fingerprint")
    location = str(src.path) if source_type == "local_file" else None
    key = source_key or sha
    c.execute("""INSERT INTO vod_match_segments
        (source_key,match_id,source_type,location,source_sha,stream_index,timebase_num,
         timebase_den,start_pts,end_pts,boundaries_json,hud_layout,camera_state,verified_score)
         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
         ON CONFLICT(source_key,match_id,start_pts) DO UPDATE SET
          source_type=excluded.source_type, location=excluded.location,source_sha=excluded.source_sha,
          stream_index=excluded.stream_index,timebase_num=excluded.timebase_num,
          timebase_den=excluded.timebase_den,end_pts=excluded.end_pts,
          boundaries_json=excluded.boundaries_json,hud_layout=excluded.hud_layout,
          camera_state=excluded.camera_state,verified_score=excluded.verified_score,
          indexed_utc=CURRENT_TIMESTAMP""",
              (key, mid, source_type, location, sha, src.stream, src.time_num, src.time_den,
               start, end, json.dumps(boundaries, separators=(",", ":")), layout, camera, score))


def _av(src, first, end, threads):
    with av.open(str(src.path), options={"protocol_whitelist": "file"}) as c:
        s = c.streams[src.stream]
        s.codec_context.thread_count = threads
        s.codec_context.thread_type = "AUTO"
        # MPEG-TS seeking can return the following keyframe even with
        # backward=True. Decode through the preceding GOP for precise starts.
        anchor = max(src.first, first - round(12 * src.time_den / src.time_num))
        if anchor > src.first:
            c.seek(anchor, stream=s, backward=True, any_frame=False)
        for img in c.decode(s):
            if img.pts is None:
                raise ValueError("Video frame lacks a presentation timestamp")
            if img.pts >= end + (src.time_den // (4*src.time_num)):
                return
            if img.pts >= first:
                yield int(img.pts), img


def _context():
    import torch
    # On Windows the SDK's implicit context can be destroyed while a DLPack
    # consumer still owns a frame. Borrow Torch's current primary context.
    import ctypes
    import sys
    torch.cuda.set_device(0)
    torch.cuda.init()
    driver = ctypes.WinDLL("nvcuda.dll") if sys.platform == "win32" else ctypes.CDLL("libcuda.so.1")
    ctx = ctypes.c_void_p()
    if driver.cuCtxGetCurrent(ctypes.byref(ctx)) != 0 or not ctx.value:
        raise RuntimeError("No current Torch CUDA context")
    return ctx.value


def _nv(src, first, end, packet_offset=None, *, space=None, skip=None):
    # The current primary CUDA context must be used by both libraries.
    import torch
    import PyNvVideoCodec as n
    context = _context()
    dm = n.CreateDemuxer(filename=str(src.path))
    if (dm.GetTimebaseNum(), dm.GetTimebaseDen()) != (src.time_num, src.time_den):
        raise ValueError("Demuxer time base disagreement")
    output = n.OutputColorType.RGB if space is None else n.OutputColorType.NATIVE
    decoder = n.CreateDecoder(gpuid=0, codec=dm.GetNvCodecId(), cudacontext=context,
                              cudastream=torch.cuda.current_stream().cuda_stream,
                              usedevicememory=True, outputColorType=output)
    packets = iter(dm)
    if packet_offset:
        # PyNvVideoCodec 3 seeks to a packet index, not seconds or PTS.
        p = dm.Seek(int(packet_offset))
        if p.pts <= first:
            packets = itertools.chain((p,), dm)
        else:
            raise ValueError("Indexed seek skipped the requested first frame")
    for p in packets:
        if skip is not None and p.bsl and p.pts in skip:
            continue
        for img in decoder.Decode(p):
            pts = int(img.timestamp)
            if pts >= end + (0 if skip is not None else src.time_den // (4*src.time_num)):
                return
            if pts >= first:
                # SDK 3 reuses its RGB conversion surface at the next Decode.
                # Transfer to the Torch device pool on the same stream before
                # advancing. No host transfer, including for the final delayed B-frame.
                tensor=torch.from_dlpack(img)
                if space is not None:
                    from .nv12 import rgb
                    yield pts,rgb(tensor,space)
                else:
                    yield pts,tensor.clone()
                del tensor


def _surfaces(src, stamps, first, end, hz):
    """Choose copies inside one decoded batch, retaining all original PTS.

    At 60 fps a batch can contain two candidates for the same 30 Hz
    exposure. Copy only its nearest one. Adjacent batches still compete at
    their shared edge. At the target frame rate grid_tick may move a sample
    to correct jitter, so no surface is discarded early.
    """
    available=[i for i,t in enumerate(stamps) if first<=t<end+src.time_den//(4*src.time_num)]
    if src.rate_num*100<=101*hz*src.rate_den:
        return available,available
    chosen={}
    for i in available:
        pts=stamps[i]
        tick=src.tick(pts,hz,first)
        err=abs((pts-first)*hz*src.time_num-tick*src.time_den)
        choice=(err,pts,i)
        if tick not in chosen or choice<chosen[tick]:
            chosen[tick]=choice
    return available,sorted(i for _,_,i in chosen.values())


def _threaded(src, first, end, packet_offset=None, *, hz=30, space=None, transfer=None):
    """Bound the native decoder queue and own each returned batch before reuse."""
    import torch
    import PyNvVideoCodec as n
    context = _context()
    stream = torch.cuda.current_stream()
    if not stream.cuda_stream:
        raise ValueError("An explicit decode stream is required")
    if packet_offset:
        raise ValueError("Packet and presentation indices are different")
    size = 12
    output = n.OutputColorType.RGB if space is None else n.OutputColorType.NATIVE
    decoder = n.ThreadedDecoder(str(src.path),2*size,gpu_id=0,cuda_context=context,
                  cuda_stream=stream.cuda_stream,use_device_memory=True,
                  output_color_type=output)
    try:
        while raw:=decoder.get_batch_frames(size):
            stamps=[int(frame.timestamp) for frame in raw]
            available,take=_surfaces(src,stamps,first,end,hz)
            if take:
                # The SDK can recycle every surface at the next batch
                # request. Finish the owned transfer before that request,
                # including any samples still held by the clock voter.
                tensors=[torch.from_dlpack(raw[i]) for i in take]
                if transfer is not None:
                    images=transfer.pack(src,first,hz,[stamps[i] for i in take],tensors,space=space)
                else:
                    owned=torch.stack(tensors)
                    if space is not None:
                        from .nv12 import rgb
                        owned=rgb(owned,space)
                    images=owned.unbind()
                stream.record_event().synchronize()
                del tensors
                copied=dict(zip(take,images,strict=True))
                for i in available:
                    yield stamps[i],copied.get(i)
            if min(stamps)>=end+src.time_den//(4*src.time_num):
                break
    finally:
        stream.synchronize()
        decoder.end()


def _display_order(reader, count=4):
    """Repair small presentation inversions at segment joins, never a clock reset."""
    import heapq
    pending = []
    for order, (pts, image) in enumerate(reader):
        heapq.heappush(pending, (pts, order, image))
        if len(pending) > count:
            pts, _, image = heapq.heappop(pending)
            yield pts, image
    while pending:
        pts, _, image = heapq.heappop(pending)
        yield pts, image


def grid_tick(src,pts,hz,first,previous=None):
    """Suppress quantization chatter at half-frame boundaries on 29.97 fps.

    Millisecond timestamp quantization can alternate two nearest grid cells
    several times for one phase crossing. Keep each genuine exposure in order
    through that narrow band. An actual dropped frame still leaves a gap.
    The original PTS remains the only time used for export and replay.
    """
    tick=src.tick(pts,hz,first)
    if (previous is not None and tick!=previous+1
            and abs(src.rate_num-hz*src.rate_den)*100<hz*src.rate_den):
        expected=previous+1
        error=abs((pts-first)*hz*src.time_num-expected*src.time_den)
        # When a phase correction becomes necessary, prefer a subframe
        # between inference centres. The extra allowance is bounded by 3 ms.
        bound=58 if hz==30 and expected%5==2 else 54
        if error*100<=src.time_den*bound:
            tick=expected
    return tick


BACKENDS = ("nv","threaded","native","native_threaded","av","cpu_nv12","dual")


def frames(src, *, backend="av", start=None, end=None, hz=30, nv12=False,
           threads=8, packet_offset=None, pulse=lambda: None, transfer=None, telemetry=None):
    """Ordered iterator, with one candidate held for nearest-frame selection.

    NVDEC hands out a CUDA DLPack tensor without a host copy. CPU mode converts
    only selected frames and can provide compact NV12 at 6 Hz for a second feed.
    """
    first = src.first if start is None else int(start)
    limit = src.end if end is None else min(src.end, int(end))
    if first < src.first or first >= limit or hz <= 0 or threads < 1:
        raise ValueError("Invalid decode interval")
    if transfer is not None and backend not in ("threaded","native_threaded"):
        raise ValueError("Slab transfer requires a threaded decoder")
    upload=None
    if backend in ("nv","threaded","native","native_threaded","dual"):
        if nv12:
            raise ValueError("NV12 is reserved for the CPU feeder")
        import torch
        space=None
        if backend.startswith("native"):
            from .nv12 import matrix
            space=matrix(src)
        consumer = torch.cuda.current_stream()
        # SDK 3 on Windows crashes while releasing buffers on stream zero.
        # The extractor runs on one explicit stream. Bridge callers on
        # the default stream with a CUDA event, without a second copy.
        def read(source,a,b,offset):
            if backend=="dual":
                if offset:
                    return _nv(source,a,b,offset)
                from . import dual
                return dual.read(source,a,b,hz,pulse,telemetry=telemetry)
            if backend in ("nv","native"):
                return _nv(source,a,b,offset,space=space)
            return _threaded(source,a,b,offset,hz=hz,space=space,transfer=transfer)
        if consumer.cuda_stream:
            it = read(src, first, limit, packet_offset)
            materialize = lambda tensor: tensor
        else:
            stream = torch.cuda.Stream()

            def explicit():
                reader = read(src, first, limit, packet_offset)
                try:
                    while True:
                        with torch.cuda.stream(stream):
                            item = next(reader, None)
                        if item is None:
                            break
                        yield item
                finally:
                    with torch.cuda.stream(stream):
                        reader.close()

            it = explicit()

            def materialize(tensor):
                consumer.wait_stream(stream)
                tensor.record_stream(consumer)
                return tensor

        def convert(image):
            if image is None:
                raise ValueError("Selected presentation surface was discarded")
            result = materialize(image)
            if result.shape != (src.height, src.width, 3) or result.dtype != torch.uint8:
                raise ValueError("NVDEC changed the output format")
            return result
    elif backend == "cpu_nv12":
        from .nv12 import Upload, matrix
        if nv12 or packet_offset:
            raise ValueError("Expected a display interval and RGB consumer")
        upload=Upload(src,matrix(src))
        it = _av(src, first, limit, threads)

        def convert(image):
            return upload(image.to_ndarray(format="nv12"))
    elif backend == "av":
        it = _av(src, first, limit, threads)

        def convert(image):
            return image.to_ndarray(format="nv12" if nv12 else "rgb24")
    else:
        raise ValueError(backend)
    layout = "nv12" if nv12 else "rgb"
    candidate = None
    last_pts = None
    check = 0.0
    try:
        for pts, image in _display_order(it):
            if pts >= limit:
                break
            if last_pts is not None and pts < last_pts:
                raise ValueError("Discontinuous presentation clock. Split the input at the reset.")
            last_pts = pts
            if time.monotonic() >= check:
                pulse()
                check = time.monotonic() + .5
            tick = grid_tick(src,pts,hz,first,candidate[0] if candidate else None)
            if tick * src.time_den >= (limit - first) * hz * src.time_num:
                continue
            error = abs((pts - first) * hz * src.time_num - tick * src.time_den)
            if candidate is not None:
                if tick == candidate[0]:
                    if candidate[1] <= error:
                        continue
                else:
                    yield Frame(candidate[0], candidate[2], convert(candidate[3]), layout)
            candidate = tick, error, pts, image
        if candidate is not None:
            yield Frame(candidate[0], candidate[2], convert(candidate[3]), layout)
    finally:
        try:
            it.close()
        finally:
            if upload is not None:
                upload.close()


def cpu_feeder(src, *, device=False, **kwargs):
    """Eight decoder threads, materializing only the nearest true 6 Hz samples."""
    return frames(src,backend="cpu_nv12" if device else "av",hz=6,nv12=not device,**kwargs)
