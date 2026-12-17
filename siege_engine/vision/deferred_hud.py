"""Delay only the 6 Hz branch for the lower-third vote, never the RGB ring.

A batch is finalized at the same future sample as Alignment.delayed. Both
the original pitch pixels and the unwarped timestamp order are retained.
Neither a missing decision tick nor a non-live batch can delay the clock.
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import Future

import numpy as np
import torch

from . import ops
from .hud_alignment import banner,banner_rows,banner_strength
from .readout import Readout


def live_statistics(probe,previous):
    """Keep cut decisions on the original six-Hz thumbnail sequence."""
    turf,thumb=ops.grass(probe)
    a=torch.cat((previous if previous is not None else thumb[:1],thumb))
    motion=(a[1:]-a[:-1]).abs().mean((1,2,3))
    return torch.stack((turf,motion),1),thumb[-1:].clone()


class Gate:
    """Read the next batch's live mask, banner and clock on the decode stream.

    Only small CPU statistics cross the scheduling boundary. The reader
    still owns the samples until the consumer explicitly retires the slab.
    No late banner decision is made here. The future context remains fixed.
    """
    def __init__(self,board):
        self.board=board
        self.next=0
        self.rows=deque()

    def prepare(self,reader):
        previous=None
        try:
            for batch in reader:
                tick,count,rgb=batch[:3]
                if tick!=self.next or len(self.rows)>=2 or len(rgb)!=5*count+16:
                    raise ValueError("Unordered live decision queue")
                probe=rgb[10:10+count*5:5]
                stats,previous=live_statistics(probe,previous)
                sample,strength=with_banner(probe,stats)
                if self.board is not None:
                    self.board.add(probe,tick,sample[:,0])
                self.rows.append((tick,count,sample,strength))
                self.next+=count
                yield batch
        finally:
            reader.close()

    def take(self,tick,count):
        if not self.rows:
            raise ValueError("Missing live decision batch")
        first,n,sample,strength=self.rows.popleft()
        if (first,n)!=(tick,count):
            raise ValueError("Live decision clock mismatch")
        return sample,strength


def stage(array,device):
    """A fresh CPU index array can be staged without waiting for all past kernels."""
    return torch.from_numpy(array).to(device=device,non_blocking=True)


def with_banner(probe,stats):
    """One host barrier for the live gate and the lower-third vote."""
    rows=banner_rows(probe)
    if stats.ndim!=2 or len(stats)!=len(probe) or stats.dtype!=torch.float32:
        raise ValueError("Invalid live decision batch")
    combined=torch.cat((stats.contiguous().view(torch.uint8),rows.reshape(len(stats),-1)),1)
    # Read as bytes to preserve all float bits including near cut thresholds.
    host=combined.cpu().numpy()
    size=stats.shape[1]*4
    return host[:,:size].copy().view(np.float32),banner_strength(host[:,size:].reshape(rows.shape))


def line_requests(out,indices,distinct,arrows=None):
    """Choose line exposures independently of whether a player has a name."""
    detected=(out.radar[indices,:,2:4].max(2)>160).sum(1)
    request=(detected<8)|out.cut[indices]|(indices%12==0)
    if distinct:
        x,q=out.bodies[indices,:,0],out.bodies[indices,:,3]
        border=(((x<=20)|(x>=940))&(q>=.40)).sum(1)
        if arrows is not None:
            border+=arrows.sum(1,dtype=np.int64)
        request|=border>=3
    return np.flatnonzero(request)


def send_lines(indices,frames,markings,pitch_mask,grid=None):
    if grid is not None:
        from .player_grid import sample
        frames=sample(frames,grid)
    if pitch_mask:
        from .markings import packed
        masks=packed(ops.rgb_at(frames,540,960),pitch_mask).cpu().numpy()
    else:
        masks=ops.marking_mask(frames).cpu().numpy()
    markings.add(indices,masks)


class Delayed:
    def __init__(self,reader,out,classic,alignment,markings,pitch_mask,rim_worker):
        self.reader=reader
        self.out=out
        self.classic=classic
        self.alignment=alignment
        self.markings=markings
        self.pitch_mask=pitch_mask
        self.rim_worker=rim_worker
        self.waiting=deque()
        self.end=0
        self.pending=None
        self.advanced=None
        self.transfers=0

    def advance(self,tick,strength):
        """Queue one mature batch while the following detection work is pending.

        A new layout vote may change the next reader, so no work is speculated
        before layout lock. The 16-tick horizon and all line choices are fixed.
        """
        end=tick+len(strength)
        if (self.advanced is not None or tick!=self.end or end>len(self.out.live)
                or not len(strength)):
            raise ValueError("Out-of-order HUD vote")
        self.alignment.strength[tick:end]=strength
        self.advanced=end
        if (self.waiting and self.waiting[0][0]+16<=end and self.reader.probe.locked):
            batch=self._measure()
            grids,edges=batch[-2:]
            if edges is not None:
                raise ValueError("Cannot prefetch an unresolved layout")
            self.pending=(batch[:-2],Readout(self.reader.copy_stream,grids))
            self.transfers+=1

    def add(self,rgb,tick,count,selected,arrows=None):
        if tick!=self.end or len(rgb)!=5*count+16:
            raise ValueError("Non-contiguous HUD batches")
        if self.advanced is not None and tick+count!=self.advanced:
            raise ValueError("HUD vote and detector batch differ")
        self.end=tick+count
        if self.advanced is None:
            self.alignment.strength[tick:self.end]=banner(rgb[10:10+count*5:5])
        else:
            self.advanced=None
            if self.pending is not None:
                batch,copy=self.pending
                self.pending=None
                self._accept(*batch,copy.arrays()[0],None)
        while self.waiting and self.waiting[0][0]+16<=self.end:
            self._read()
        if len(selected):
            # clone detaches the scheduling queue from the 30 Hz storage
            # and from the native-resolution OCR exposures in the producer.
            context=rgb[::5].clone(memory_format=torch.contiguous_format)
            self.waiting.append((self.end,tick,selected,context,arrows))

    def _measure(self):
        reader=self.reader
        _,tick,selected,original,arrows=self.waiting.popleft()
        indices=tick+selected
        pick=(stage(selected,original.device) if getattr(self.reader,"pre_gate",False)
              else torch.as_tensor(selected,device=original.device))
        context=self.alignment.apply(original,tick)
        grids,edges,keys,extra=reader._radar(context,pick,indices,self.rim_worker)
        return original,arrows,indices,selected,context,pick,keys,extra,grids,edges

    def _read(self):
        *batch,grids,edges=self._measure()
        self._accept(*batch,grids.cpu().numpy(),edges.cpu().numpy() if edges is not None else None)

    def _accept(self,original,arrows,indices,selected,context,pick,keys,extra,grids,edges):
        reader=self.reader
        radar,primary=reader._read_radar(context,pick,indices,self.rim_worker,grids,edges,keys,extra)
        if isinstance(radar,Future):
            radar=radar.result()
        self.out.radar[indices]=radar
        self.classic[indices]=primary
        need=line_requests(self.out,indices,reader.distinct_lines,arrows)
        if len(need):
            frames=original[torch.as_tensor(selected[need]+2,device=original.device)]
            send_lines(indices[need],frames,self.markings,self.pitch_mask,getattr(self.reader,"grid",None))

    def finish(self):
        if self.end!=len(self.out.live) or self.advanced is not None or self.pending is not None:
            raise ValueError("Incomplete HUD decision clock")
        while self.waiting:
            self.reader.check()
            self._read()
