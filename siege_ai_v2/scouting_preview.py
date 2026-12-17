"""A streaming scoreboard and radar pass with no whole-match video spool.

The scoreboard samples every third frame. For the other two only a 300x160
radar window is used. Retain the same JPEG sampling as the original reader,
with macroblock-aligned margins for colour interpolation, then discard the
rest of the picture. The scoring and tracking models remain unchanged.
"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import subprocess

import cv2
import numpy as np

from .hls_streamer import find_ffmpeg_exe
from .scouting_name_scan import guard
from .source_alignment import seek

FULL = (720,1280,3)
BOUNDS = (550,710,490,790)
QUALITY = [cv2.IMWRITE_JPEG_QUALITY,93]


class RadarFrame:
    """A view in source coordinates. Reject accidental reads outside the window."""
    shape = FULL
    __slots__ = ("tile",)

    def __init__(self, tile):
        self.tile = tile

    def __getitem__(self, key):
        y,x = key
        a,b,left,right = BOUNDS
        if not (isinstance(y,slice) and isinstance(x,slice) and y.step is x.step is None
                and None not in (y.start,y.stop,x.start,x.stop)
                and a<=y.start<y.stop<=b and left<=x.start<x.stop<=right):
            raise IndexError("outside radar crop")
        return self.tile[y.start-a:y.stop-a,x.start-left:x.stop-left]


def prepare(i, frame):
    full = i%3 == 0
    source = frame if full else frame[528:720,464:816]
    ok, packed = cv2.imencode(".jpg",source,QUALITY)
    if not ok:
        raise OSError("Preview encoding failed")
    image = cv2.imdecode(packed,cv2.IMREAD_COLOR)
    if image is None:
        raise OSError("Preview decoding failed")
    tile = image[550:710,490:790] if full else image[22:182,26:326]
    return (image if full else None),RadarFrame(tile.copy())


class Samples:
    def __init__(self, frames, n, radar, pulse):
        self.frames = frames
        self.n = n
        self.radar = radar
        self.pulse = pulse
        self.tiles = []
        self.last = None

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        if not 0<=i<self.n or i<len(self.tiles)-1 or i%3:
            raise IndexError("scoreboard sample out of order")
        while len(self.tiles)<=i:
            self.advance()
        return self.last

    def advance(self):
        i = len(self.tiles)
        if i%90==0:
            self.pulse()
        self.last, tile = next(self.frames)
        if self.radar.enabled:
            self.radar.append(tile[566:694,528:752])
        self.tiles.append(tile)
        if (i+1)%1000==0:
            print("Reading scoreboard and radar",i+1,"/",self.n,flush=True)

    def finish(self):
        while len(self.tiles)<self.n:
            self.advance()
        self.last = None
        if next(self.frames,None) is not None:
            raise ValueError("unexpected extra frames")
        return self.tiles


def unpack(pipe, n, pool):
    pending = deque()
    for i in range(n):
        image = np.empty(FULL,np.uint8)
        if pipe.readinto(image)!=image.nbytes:
            raise OSError(f"Preview ended at {i}/{n}")
        pending.append(pool.submit(prepare,i,image))
        if len(pending)>=12:
            yield pending.popleft().result()
    while pending:
        yield pending.popleft().result()


@contextmanager
def preview(url, start, duration, radar, pulse=guard):
    guard()
    n = duration*6
    begin,filters = seek(start,6)
    cmd = [find_ffmpeg_exe(),"-nostdin","-loglevel","error","-rw_timeout","20000000",
           "-reconnect","1","-reconnect_streamed","1","-reconnect_delay_max","5",
           "-ss",str(begin),"-threads","6","-i",url,"-map","0:v:0","-an","-filter_threads","2",
           "-vf",filters+",scale=1280:720","-frames:v",str(n),"-pix_fmt","bgr24","-f","rawvideo","pipe:1"]
    with ExitStack() as stack:
        pool = stack.enter_context(ThreadPoolExecutor(3,thread_name_prefix="preview"))
        proc = stack.enter_context(subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)))
        samples = Samples(unpack(proc.stdout,n,pool),n,radar,pulse)
        try:
            yield samples
            if len(samples.tiles)!=n or proc.wait(timeout=15):
                raise OSError("Incomplete broadcast preview")
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
