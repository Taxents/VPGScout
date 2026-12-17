"""Screen a linked public broadcast once and reuse the verified segments.

The scouting source resolver still applies the league, roster, clock,
opponent and two-club rules. Sparse MPEG-TS decoding only proposes a range.
Dense extraction must independently verify both halves and the final score.
"""
from bisect import bisect_right
from contextlib import contextmanager
from io import BytesIO

import av
import cv2

from . import public_vod


def _corner(frame):
    # Crop at the same normalized boundary as the regular board reader.
    rgb=frame.to_ndarray(format="bgr24")
    h,w=rgb.shape[:2]
    return cv2.resize(rgb[:round(h/6),:round(w/5)],(256,120))


def sample(data,offset_us,pulse):
    """Prefer a nearby I-picture. Decode normally for a long GOP or tail."""
    for key_only in (True,False):
        pulse()
        with av.open(BytesIO(data),format="mpegts",options={"protocol_whitelist":"file"}) as c:
            if not c.streams.video:
                raise ValueError("A video stream is required")
            stream=c.streams.video[0]
            ctx=stream.codec_context
            if not (160<=ctx.width<=8192 and 90<=ctx.height<=4320):
                raise ValueError("Unsupported recording size")
            ctx.thread_count=2
            if key_only:
                ctx.skip_frame="NONKEY"
            first=stream.start_time
            if first is None or not stream.time_base:
                raise ValueError("Missing video presentation time")
            best,delta=None,float("inf")
            for i,frame in enumerate(c.decode(stream)):
                if i%30==0:
                    pulse()
                if frame.pts is None or (key_only and not frame.key_frame):
                    continue
                diff=round((frame.pts-first)*stream.time_base*1_000_000)-offset_us
                if abs(diff)<delta:
                    best,delta=frame,abs(diff)
                if diff>=0:
                    break
            if best is not None and delta<=(900_000 if key_only else 160_000):
                return _corner(best)
    return None


class Locator:
    """One recording per object. Only the advancing scoreboard can identify a match."""
    def __init__(self,vod,pulse):
        self.vod=str(vod)
        self.pulse=pulse
        self.pieces=public_vod.Pieces()
        self.catalog=None
        self.readings={}

    def open(self):
        self.pulse()
        if self.catalog is None:
            self.catalog,self.height=public_vod.resolve(self.vod)
            self.starts=[p.at_us for p in self.catalog]
        return self.catalog

    def read(self,t):
        from siege_ai_v2.coverage import board_region,read_board
        from siege_engine.vision.board import reader
        self.pulse()
        if t in self.readings:
            return self.readings[t]
        stamp=round(t*1_000_000)
        parts=self.open()
        index=bisect_right(self.starts,stamp)-1
        if index<0 or stamp>=parts[index].end_us:
            return None
        part=parts[index]
        raw=self.pieces.read(part)
        patch=sample(raw,stamp-part.at_us,self.pulse)
        self.pulse()
        region=board_region(patch) if patch is not None else None
        reading=read_board(region,reader()) if region is not None and region[2]>=37 else None
        self.readings[t]=reading
        return reading

    def inspect(self,item,tags=(),window=None):
        from siege_ai_v2.scouting_sources import discover,NotPublic
        if item["vod"]!=self.vod:
            raise ValueError("Locator belongs to another broadcast")
        try:
            self.open()
            return discover(self.read,item,tags,window)
        except PermissionError:
            raise NotPublic("This recording is restricted") from None

    def resolve(self,db,mid,tags=(),window=None):
        from siege_ai_v2.scouting_sources import resolve
        return resolve(db,mid,tags,vod=self.vod,window=window,inspector=self.inspect)


@contextmanager
def located(db,mid,pulse,*,vod=None,tags=(),window=None):
    """Share only the uniquely matched view with the input worker.

    A request for an unspecified feed must check every possible feed.
    In that case avoid retaining a separate cache per candidate. Saved and
    manually selected windows still get the usual camera and dense checks.
    """
    from siege_ai_v2.scouting_sources import resolve
    retained=None
    def inspect(item,tags,window):
        nonlocal retained
        probe=Locator(item["vod"],pulse)
        try:
            answer=probe.inspect(item,tags,window)
            if retained is None:
                retained=probe
            return answer
        finally:
            if retained is not probe:
                probe.pieces.clear()
    try:
        pulse()
        spec=resolve(db,mid,tags,vod=vod,window=window,inspector=inspect)
        if retained is not None and retained.vod!=spec[0]:
            raise ValueError("Selected view and checked source disagree")
        if retained is None:
            retained=Locator(spec[0],pulse)
        yield spec,retained
    finally:
        if retained is not None:
            retained.pieces.clear()
