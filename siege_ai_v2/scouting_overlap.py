"""Share selected camera frames across scouting readers, with bounded backpressure.

The 6 Hz image is the middle frame of each 30 Hz group of five. The camera
still evaluates all five. Nothing is published until the normal binding,
lineup, model and completeness checks pass. An interrupted job can use its
finished camera blocks with the ordinary random-access reader next time.
"""
from collections import deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
from pathlib import Path
import time
import zlib

import numpy as np

from .scouting_name_scan import guard


def wait(future, pulse=guard):
    # A busy worker must not leave the UI lease or the game guard unattended.
    while not future.done():
        try:
            return future.result(timeout=.5)
        except FutureTimeout:
            if not future.done():
                pulse()
    return future.result()


def memory_ok():
    import psutil
    return psutil.virtual_memory().available >= 6 * 1024**3


class Field:
    """Retain marking masks and matched points, never a second video."""

    def __init__(self, executor, count):
        self.executor = executor
        self.count = count
        self.pending = deque()
        self.masks = []
        self.moves = []
        self.previous = None
        self.memory = 0

    @staticmethod
    def prepare(image, mask):
        from .turf_motion import prepare
        return zlib.compress(mask, 1), prepare(image)

    def push(self, image, mask):
        self.pending.append(self.executor.submit(self.prepare, image, mask))
        if len(self.pending) >= 16:
            self.drain()

    def drain(self):
        from .turf_motion import track
        packed, current = wait(self.pending.popleft())
        self.memory += len(packed)
        self.masks.append(packed)
        self.moves.append(None if self.previous is None else self.executor.submit(track, self.previous, current))
        self.previous = current

    def finish(self):
        while self.pending:
            self.drain()
        self.previous = None
        if len(self.masks) != self.count:
            raise ValueError("Incomplete field measurements")

    def fit(self, t, start, model):
        from .field_registration import fit_mask
        from .turf_motion import fit_track
        mask = np.frombuffer(zlib.decompress(self.masks[t]), np.uint8).reshape(540,960)
        fit = fit_mask(mask, model)
        move = fit_track(self.moves[t].result(), model) if t > start else None
        if fit:
            scale,origin,name,q = fit
            fit = [scale,origin.tolist(),name,q]
        return t,fit,move

    def extract(self, start, end, model):
        if not 0 <= start < end <= len(self.masks):
            raise ValueError("Invalid cached field window")
        fits, movements = {}, {}
        # Submit only a few frames at once so FC can interrupt promptly.
        for first in range(start, end, 16):
            guard()
            jobs = [self.executor.submit(self.fit, t, start, model)
                    for t in range(first, min(first+16, end))]
            for job in jobs:
                t, fit, move = wait(job)
                if fit:
                    fits[t] = fit
                if move:
                    movements[t] = move
        return fits, movements


class Stream:
    def __init__(self, db, spec, registered, pulse, stack):
        from . import recovery_signals as signals
        self.db = db
        self.n = spec["duration"]*6
        self.meta = dict(id=spec["mid"],vod=spec["vod"],start=spec["start"],fps=6,
                         frames=range(self.n),source_screen=registered)
        self.source = signals.source_id(self.meta)
        self.layout = registered["layout"]
        self.weights = Path(__file__).with_name("models") / f"recovery-{self.layout}-v1.pt"
        self.weight_hash = sha256(self.weights.read_bytes()).hexdigest()
        self.roster = signals.digest(signals.lineup(db,self.meta))
        self.reader_id = signals.version()
        self.pulse = pulse
        self.started = time.monotonic()
        self.readers = stack.enter_context(ThreadPoolExecutor(1,thread_name_prefix="scout"))
        field_workers = stack.enter_context(ThreadPoolExecutor(2,thread_name_prefix="geometry"))
        self.field = Field(field_workers,self.n)
        self.ready = self.readers.submit(self.open)
        self.frames = {}
        self.camera = {}
        self.hashes = {}
        self.inflight = deque()
        self.blocks = {}
        self.start = 0
        self.received = 0
        self.bound = False

    def open(self):
        from .scouting_block_reader import Reader
        from .recovery_signals import lexicon
        guard()
        table, n = lexicon(self.db,self.meta)
        if not table:
            raise ValueError("fixture has no eligible handles")
        return Reader(self.meta,table,self.weights), table, n

    def observe(self, indices, images):
        for i in indices:
            if i%5 != 2:
                continue
            t = i//5
            if t != self.received or t >= self.n:
                raise ValueError("Non-contiguous camera samples")
            sample = images[i]
            self.frames[t] = sample[0]
            self.field.push(sample[0],sample[6])
            self.received += 1
        self.submit()

    def checkpoint(self, first, rows, raw):
        if first%1800 or len(rows) != min(1800, self.n*5-first):
            raise ValueError("Invalid camera checkpoint")
        start = first//5
        self.camera[start] = rows
        self.hashes[start] = sha256(raw).hexdigest()
        self.submit()
        pct = 32 + round(34*self.received/self.n)
        self.pulse(pct, f"Tracking and recognition   {(self.received+359)//360}/{(self.n+359)//360}")

    def submit(self):
        from .scouting_block_reader import bounds
        if self.start not in self.camera:
            return
        start = self.start
        end = min(start+360,self.n)
        left,right = bounds(start,end,self.n,True)
        if self.received < right:
            return
        # A minute of 720p frames is about 1 GiB. Keep at most one waiting
        # for the ordered reader. A slow CPU naturally slows the decoder.
        while self.inflight and (self.inflight[0][1].done() or len(self.inflight) >= 2):
            self.consume()
        images = [self.frames[t] for t in range(left,right)]
        for t in range(left,end-2):
            del self.frames[t]
        reader,_,_ = wait(self.ready,self.pulse)
        job = self.readers.submit(reader.block,self.camera.pop(start),start,end,images)
        self.inflight.append((start,job))
        self.start = end

    def consume(self):
        start,job = self.inflight.popleft()
        self.blocks[start] = wait(job,self.pulse)

    def finish(self):
        self.submit()
        if self.received != self.n or self.start != self.n or self.camera:
            raise ValueError("Incomplete shared camera frames")
        self.frames.clear()
        self.field.finish()
        print("Shared camera",self.source["fixture"],self.received,
              "mask MiB",round(self.field.memory/2**20,1),round(time.monotonic()-self.started,1),flush=True)

    def bind(self, spec):
        # The foreground solver may have spent a minute on camera calibration.
        # Fail closed if its camera files or player IDs changed in that time.
        for key,value in (("source",self.source),("weights",self.weight_hash),
                          ("lineup",self.roster),("reader",self.reader_id),
                          ("camera",[self.hashes[t] for t in range(0,self.n,360)])):
            if spec[key] != value:
                raise ValueError(f"Unbound parallel observations ({key})")
        while self.inflight:
            self.consume()
        if len(self.blocks) != len(self.hashes):
            raise ValueError("Missing recognition blocks")
        self.bound = True
        _,table,n = wait(self.ready,self.pulse)
        return table,n

    def geometry(self,meta):
        from .recovery_signals import source_id
        if not self.bound or source_id(meta) != self.source:
            raise ValueError("Unbound parallel geometry")
        return self.field


@contextmanager
def overlap(db,spec,root,pulse,enabled=True):
    # Existing or interrupted jobs follow the fully resumable reader.
    if not enabled or (root/"measurements").exists() or (root/"primary.txt").exists() or not memory_ok():
        yield None
        return
    registered = json.loads((root/"source.json").read_bytes())
    with ExitStack() as stack:
        stream = Stream(db,spec,registered,pulse,stack)
        yield stream
