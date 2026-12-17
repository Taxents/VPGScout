"""Single-source, bounded device pipeline for camera, ball and HUD evidence.

Camera detections are always tied to presentation time. Inputs that lack a
required neighbour may still yield a player or radar detection. They never
become a synthetic motion observation. A missing row is left invalid.
"""
from __future__ import annotations

import argparse
from collections import Counter
from functools import partial
import json
from pathlib import Path
import time

import cv2
import numpy as np
import torch

from . import decoder, ops, fusion, indicators, ball_features, deferred_hud
from .overlap import prefetch, PitchLines, FrameRing
from .observations import Observations
from .trt_runtime import Detector


def pulse():
    from siege_ai_v2.gpu_bench import guard
    guard()


def batches(source, n, backend, device, start, end, size, check, *, retain_heads=False, native_pairs=False,
            resize_kernel=None, packet_offset=None, ring=None, transfer=None, telemetry=None):
    """Finite ring with ten frames of HUD context and a three-frame ball halo."""
    if transfer is not None and (ring is None or (source.height,source.width) not in ((540,960),(720,1280))):
        raise ValueError("Expected a display-size decode ring")
    reader = decoder.frames(source, backend=backend, start=start,end=end,pulse=check,
                            packet_offset=packet_offset,
                            **({"telemetry":telemetry} if telemetry is not None else {}),
                            **({"transfer":transfer} if transfer is not None else {}))
    cache = {}
    native = {}
    height, width = (540,960) if source.height <= 540 else (720,1280)
    if abs(source.width/source.height - 16/9) > .06:
        raise ValueError("Non-broadcast aspect ratio")
    empty = torch.zeros((height,width,3), device=device,dtype=torch.uint8)
    try:
        for tick in range(0,n,size):
            check()
            count = min(n - tick,size)
            base = 5*tick-8
            stop = 5*(tick+count)+8
            slab=None
            if ring is not None:
                slab=ring.take(tick,count,height,width,device)
                # The new slab already contains the full preceding halo.
                cache={i:(slab[i-base],v[1]) for i,v in cache.items()}
            if transfer is not None:
                transfer.begin(slab,base)
            if tick==0:
                cursor=next(reader,None)
                if cursor is None:
                    raise ValueError("No decodable input")
            while cursor is not None and cursor.tick < stop:
                if cursor.tick >= base:
                    image = cursor.rgb
                    if isinstance(image,np.ndarray):
                        image = torch.from_numpy(image).to(device)
                    if (retain_heads and image.shape[0] > height and cursor.tick%(5 if native_pairs else 10)==2):
                        # The common detector input is 720p. Small lettering
                        # benefits from the original 3 Hz exposures. The
                        # optional second pass checks only measured neighbours.
                        native[cursor.tick//5] = (
                            image.clone(memory_format=torch.contiguous_format)
                            if slab is not None and image.untyped_storage().nbytes()>image.nbytes
                            else image.contiguous())
                    slot=slab[cursor.tick-base] if slab is not None else None
                    if resize_kernel is not None and image.is_contiguous():
                        from .resize import downsample
                        image = downsample(image,resize_kernel,out=slot)
                    else:
                        if image.shape[:2] != (height,width):
                            image = ops.rgb_at(image[None],height,width)[0]
                        if slot is not None and (transfer is None or slot.data_ptr()!=image.data_ptr()):
                            image=slot.copy_(image)
                    cache[cursor.tick] = (image,cursor.pts)
                    if transfer is not None:
                        transfer.consumed(cursor.tick)
                cursor = next(reader,None)
            if not cache:
                raise ValueError("Recording ended before the requested boundary")
            first, last = min(cache), max(cache)
            # Duplicate boundary pixels for convolution context only. A missing
            # time stamp is tracked separately and cannot testify to an event.
            valid = np.array([cache[idx][1] if idx in cache else np.iinfo(np.int64).min
                              for idx in range(base,stop)],dtype=np.int64)
            if slab is None:
                seq=[cache.get(min(last,max(first,idx)),(empty,None))[0] for idx in range(base,stop)]
                slab=torch.stack(seq)
                del seq
            else:
                for pos in np.flatnonzero(valid==np.iinfo(np.int64).min):
                    slab[pos].copy_(cache.get(min(last,max(first,base+pos)),(empty,None))[0])
            batch = (tick,count,slab,valid)
            cache = {i:v for i,v in cache.items() if i>=stop-16}
            if retain_heads:
                exposed = {k:v for k,v in native.items() if tick <= k < tick+count}
                native = {k:v for k,v in native.items() if k >= tick+count}
                yield (*batch,exposed)
                del exposed
            else:
                yield batch
            del batch,slab
    finally:
        reader.close()


def layout_quality(rows):
    # Score both teams separately. An excess of background maxima is not support.
    top = rows[:,:,[2,3]].to(torch.int16)
    counts = (top>171).sum(1).float()
    score = counts.clamp(max=11).sum(1) - (counts-12).clamp(min=0).sum(1)*1.5
    return float((score+counts.amin(1).clamp(max=11)).mean())


def trajectory_origin(full, h, w):
    # Ignore persistent broadcast panels when placing the 30 Hz crop. Retain
    # their raw peaks for audit. Screen-space detections never grant ownership.
    x,y,q = full.unbind(-1)
    valid = ~(((x>680)&(y<155))|((x<155)&(y<105))|
              ((x>344)&(x<616)&(y>416)))
    conf = q * valid
    # Look both ways within the bounded batch. Independent full frames remain
    # available every fifth exposure if the crop misses a sudden change.
    if len(full)>1:
        points = full[:,:,:2]
        delta = (points[1:,:,None,:]-points[:-1,None,:,:]).square().sum(3)
        pair = torch.exp(-delta/(2*58**2))*conf[1:,:,None]*conf[:-1,None,:]
        support = torch.zeros_like(q)
        support[1:] += pair.amax(2)
        support[:-1] += pair.amax(1)
        conf = conf + support*.42
    k = conf.argmax(1)
    select = full[torch.arange(len(k),device=k.device),k]
    usable = conf.amax(1) > .25
    # A host-created CUDA tensor at this point would serialize the entire
    # wide detector. The fallback centres have no measurement authority.
    xy = torch.stack((torch.where(usable,select[:,0],480.),torch.where(usable,select[:,1],270.)),1)
    return xy,usable


def _measure_bodies(model,centres,*,arrows=False,landings=False,panels=False,grid=None,shadows=False):
    """Share the exact PlayerNet input exposure between the camera readers."""
    if grid is not None:
        from .player_grid import sample
        centres=sample(centres,grid)
    players,frame=ops.bodies(model,centres,return_frame=True)
    markers=indicators.detect(frame,players)
    extra=[]
    if arrows:
        from .edge_arrows import mask
        blocked=mask(frame,players,markers)
        players=players.masked_fill(blocked[:,:,None],0)
        extra.append(blocked.byte())
    if landings:
        from .landing_marks import read
        extra.append(read(frame))
    if panels:
        from .panels import probe
        extra.append(probe(frame))
    if shadows:
        extra.append(frame)
    return players,markers,*extra


class Extractor:
    def __init__(self, backend="auto", decode="auto", *, layout="auto", batch=6, names=None, board=None,
                 check=pulse, field_motion=False, overlap=False, fused=False, native_heads=False,
                 align_hud=False, edge_ball=False, flat_glyphs=False, graphs=False, fast_resize=False,
                 native_pairs=False, ball_probe=None, packed=False, resident=False, distinct_lines=False,
                 defer_motion=False, perspective=False, filter_arrows=False, cross_ball=False,
                 pack_lines=False, shared_trt=False, trt_native=None, marker_recovery=False,
                 contact_feet=False, activation_mib=0, defer_hud=False, recycle_frames=False,
                 direct_slab=False, fuse_reference=False, keeper_marks=False, mark_aperture=False,
                 landing_marks=False, extended_aperture=False, image_panels=False,
                 prefetch_hud=False, graph_pool=False, pre_gate=False, defer_feet=False,
                 player_grid=False, ball_shadows=False):
        self.backend = backend
        self.device = "cpu" if backend=="cpu" or not torch.cuda.is_available() else "cuda"
        self.decode = ("nv" if self.device=="cuda" else "av") if decode=="auto" else decode
        self.layout = layout
        self.batch = batch
        self.names = names
        self.board = board
        self.check = check
        self.field_motion = field_motion
        self.fused = fused
        self.native_heads = native_heads or native_pairs
        self.native_pairs = native_pairs
        self.ball_probe = ball_probe
        self.cross_ball = cross_ball
        self.align_hud = align_hud or cross_ball or marker_recovery or defer_hud
        self.defer_hud = defer_hud
        if prefetch_hud and not (defer_hud and packed):
            raise ValueError("Prefetch requires a detached HUD queue and packed readout")
        self.prefetch_hud=prefetch_hud
        if pre_gate and not (overlap and prefetch_hud):
            raise ValueError("Producer live decisions require overlapped decode and the detached HUD queue")
        self.pre_gate=pre_gate
        if recycle_frames and self.align_hud and not self.defer_hud:
            raise ValueError("Recycled display frames need the detached HUD queue")
        self.recycle_frames = recycle_frames
        if direct_slab and (not recycle_frames or self.decode not in ("threaded","native_threaded")):
            raise ValueError("Direct slab transfer needs a recycling threaded decoder")
        self.direct_slab=direct_slab
        self.edge_ball = edge_ball
        self.flat_glyphs = flat_glyphs
        self.marker_recovery = marker_recovery
        if keeper_marks and not marker_recovery:
            raise ValueError("Goal-area symbols require the supplementary marker reader")
        self.keeper_marks=keeper_marks
        self.landing_marks=landing_marks
        self.ball_shadows=ball_shadows
        if image_panels and not field_motion:
            raise ValueError("Fixed image panels require independent camera motion")
        self.image_panels=image_panels
        if mark_aperture and not keeper_marks:
            raise ValueError("Goal-area shape checks require the goal-area symbol reader")
        self.mark_aperture=mark_aperture
        if extended_aperture and not mark_aperture:
            raise ValueError("Extended silhouettes require the goal-area shape reader")
        self.extended_aperture=extended_aperture
        self.contact_feet = contact_feet
        if defer_feet and not contact_feet:
            raise ValueError("Deferred contact readout requires the contact detector")
        self.defer_feet=defer_feet
        if flat_glyphs and marker_recovery:
            raise ValueError("Choose only one independent marker reader")
        self.use_graphs = graphs and self.device=="cuda"
        if graph_pool and not graphs:
            raise ValueError("A shared graph pool needs graph capture")
        self.graph_pool=graph_pool
        self.fast_resize = fast_resize and self.device=="cuda"
        self.player_grid=player_grid and self.device=="cuda"
        self.grid=None
        self.graphs = None
        self.kernel = None
        if not 1 <= self.batch <= 12:
            raise ValueError("Batch must be between 1 and 12")
        self.models = {}
        self.stream = torch.cuda.Stream() if self.device=="cuda" else None
        # A long-lived stream per producer, not one CUDA allocator pool per job.
        self.decode_stream = torch.cuda.Stream() if overlap and self.stream is not None else None
        self.packed = packed
        self.resident = resident and self.device=="cuda"
        self.distinct_lines = distinct_lines
        self.defer_motion = defer_motion and field_motion
        self.perspective = perspective
        self.filter_arrows = filter_arrows
        self.pack_lines = pack_lines and self.device=="cuda"
        self.shared_trt = shared_trt and self.device=="cuda"
        if activation_mib and (not shared_trt or not 1<=activation_mib<=4096):
            raise ValueError("Activation cap requires shared TensorRT and a positive MiB value")
        self.activation_mib=activation_mib
        self.activation_pool = None
        self.trt_native = trt_native
        self.fuse_reference=fuse_reference
        self.copy_stream = torch.cuda.Stream() if packed and self.stream is not None else None

    def model(self, name):
        if name not in self.models:
            self.models[name] = Detector(name,self.backend,native=self.trt_native,
                                         fuse_reference=self.fuse_reference)
        return self.models[name]

    def _reserve_plans(self, height):
        from .trt_runtime import ActivationPool
        grid=(540,960) if height<=540 else (720,1280)
        detectors=[self.model(name) for name in
                   ("players","dark","ball","classic","discs","white","triangles")]
        plans=[p for detector in detectors for p in detector.permitted_plans(grid,contact_feet=self.contact_feet)]
        if not plans:
            return None
        if self.activation_pool is None:
            self.activation_pool=ActivationPool(self.trt_native,limit=self.activation_mib<<20)
        self.activation_pool.reserve(plans)
        for detector in detectors:
            detector.pool=self.activation_pool
        return self.activation_pool.report()

    def _radar(self, context, pick, indices, rim_worker=None):
        probe = self.probe
        options = [probe.chosen] if probe.locked else probe.modes
        positions = pick[:,None] + torch.arange(5,device=self.device)
        results = {}
        singles = {}
        additional = {}
        for tilted in dict.fromkeys(probe.tilted(tag) for tag in options):
            tile = ops.hud(context,tilted)
            if self.graphs and probe.locked and len(indices)==self.batch:
                layout=probe.chosen
                models=(self.model(probe.reader(layout)),self.model("classic"))
                def pair(temporal,classic,tiles,ticks):
                    return (ops.radar(temporal,tiles[ticks],edge=self.edge_ball),
                            ops.classic(classic,tiles[ticks[:,2]],edge=self.edge_ball))
                results[layout],singles[tilted]=self.graphs.run("radar",pair,models,tile,positions)
            else:
                windows = tile[positions]
                for layout in options:
                    if probe.tilted(layout)!=tilted:
                        continue
                    model = self.model(probe.reader(layout))
                    results[layout] = ops.radar(model,windows,edge=self.edge_ball)
                singles[tilted] = ops.classic(self.model("classic"),tile[pick+2],edge=self.edge_ball)
            if self.flat_glyphs and not tilted and "triangles" in options:
                from .glyphs import propose
                readings=propose(tile[pick+2])
                if self.edge_ball:
                    readings=torch.nn.functional.pad(readings,(0,0,0,3))
                additional["prototype"]=readings
            if self.marker_recovery:
                from .marker_recovery import propose
                def markers(image):
                    proposals=propose(image)
                    if self.mark_aperture:
                        from .keeper_marks import aperture
                        return proposals,aperture(image,proposals,extended=self.extended_aperture)
                    return (proposals,)
                centre=tile[pick+2]
                if self.graphs and probe.locked and len(indices)==self.batch:
                    readings,*checked=self.graphs.run("marker_reader",markers,(),centre)
                else:
                    readings,*checked=markers(centre)
                if readings.dtype!=torch.uint8 or readings.shape!=(len(indices),48,5):
                    raise ValueError("Invalid marker proposals")
                if self.mark_aperture:
                    filtered,=checked
                    if filtered.dtype!=readings.dtype or filtered.shape!=readings.shape:
                        raise ValueError("Invalid goal-area shape measurements")
                    if self.edge_ball:
                        filtered=torch.nn.functional.pad(filtered,(0,0,0,3))
                    additional[("aperture",tilted)]=filtered
                if self.edge_ball:
                    readings=torch.nn.functional.pad(readings,(0,0,0,3))
                additional[tilted]=readings
        edges = None if probe.locked else (
            ops.perspective_edges(context[pick+2]) if self.perspective else ops.slope_edges(context[pick+2]))
        # Enqueue all readers before the single bounded transfer.
        keys = [*results,*singles]
        grids = torch.stack([*results.values(),*singles.values(),*additional.values()])
        return grids,edges,keys,tuple(additional)

    def _read_radar(self,context,pick,indices,rim_worker,grids,edges,keys,additional):
        probe=self.probe
        if additional:
            for key,bank in zip(additional,grids[len(keys):],strict=True):
                if key=="prototype":
                    self.glyph_candidates[indices]=bank[:,:48]
                elif isinstance(key,tuple) and key[0]=="aperture":
                    self.aperture_banks[key[1]][indices]=bank[:,:48]
                else:
                    self.marker_banks[key][indices]=bank[:,:48]
            grids=grids[:len(keys)]
        if self.edge_ball:
            rim = {k:a[:,48:,[0,1,4]] for k,a in zip(keys,grids,strict=True)}
            grids = grids[:,:,:48]
            if not probe.locked:
                self.opening.append((indices,rim))
            else:
                self._margins(indices,rim)
        results = {k:a for k,a in zip(keys,grids,strict=True) if isinstance(k,str)}
        primary = {k:a for k,a in zip(keys,grids,strict=True) if isinstance(k,bool)}
        if "tilted" in results and (probe.locked or int(edges.max())>=12 or
                                    (self.perspective and edges[:,1].any())):
            h,w = context.shape[1:3]
            region = context[pick+2,round(h*550/720):round(h*710/720),round(w*512/1280):round(w*768/1280)]
            images = ops.rgb_at(region,160,256).flip(-1).cpu().numpy()
            if probe.locked and rim_worker is not None:
                # Only one batch outstanding. The worker owns these CPU
                # arrays until joined before the pitch-line sampling decision.
                pending=rim_worker.submit(fusion.tilted_opponents,results["tilted"],images)
                return pending,primary[True]
            results["tilted"] = fusion.tilted_opponents(results["tilted"],images)
        if not probe.locked:
            probe.observe(indices,results,primary,edges)
        chosen = results[probe.chosen]
        # Automatic RadarNet-v5 fallback on collapsed dark-kit / webcam-occluded frames (<12 dots)
        try:
            if isinstance(chosen, np.ndarray) and chosen.ndim == 3 and chosen.shape[2] >= 5:
                det_counts = (chosen[:, :, 2] >= 165).sum(axis=1) + (chosen[:, :, 3] >= 165).sum(axis=1)
                weak_idx = np.flatnonzero(det_counts < 12)
                if len(weak_idx) > 0 and len(weak_idx) <= 16:
                    from .radar_v5_runtime import predict_radar_5f
                    h, w = context.shape[1:3]
                    ry0, ry1 = round(h * 550 / 720), round(h * 710 / 720)
                    rx0, rx1 = round(w * 512 / 1280), round(w * 768 / 1280)
                    pick_np = pick.cpu().numpy() if hasattr(pick, "cpu") else np.asarray(pick)
                    chosen = chosen.copy()
                    for wi in weak_idx.tolist():
                        p0 = int(pick_np[wi])
                        if p0 < 0 or p0 + 5 > len(context):
                            continue
                        seq_bgr = [
                            context[p0 + df, ry0:ry1, rx0:rx1].flip(-1).cpu().numpy()
                            for df in range(5)
                        ]
                        v5 = predict_radar_5f(seq_bgr, enhance_dark=True)
                        if v5 is None:
                            break
                        if len(v5.team0_xy) + len(v5.team1_xy) > int(det_counts[wi]):
                            row_out = np.zeros((chosen.shape[1], chosen.shape[2]), dtype=chosen.dtype)
                            k_out = 0
                            for nx, ny, cf in v5.team0_xy:
                                if k_out < len(row_out):
                                    row_out[k_out] = (int(nx * 255), int(ny * 255), int(min(255, cf * 255)), 0, 0)
                                    k_out += 1
                            for nx, ny, cf in v5.team1_xy:
                                if k_out < len(row_out):
                                    row_out[k_out] = (int(nx * 255), int(ny * 255), 0, int(min(255, cf * 255)), 0)
                                    k_out += 1
                            if v5.ball_xy is not None and k_out < len(row_out):
                                bx, by, bcf = v5.ball_xy
                                row_out[k_out] = (int(bx * 255), int(by * 255), 0, 0, int(min(255, bcf * 255)))
                            chosen[wi] = row_out
        except Exception:
            pass
        return chosen,primary[probe.tilted(probe.chosen)]

    def _margins(self,indices,rim):
        layout = self.probe.chosen
        points = np.concatenate((rim[layout],rim[self.probe.tilted(layout)]),axis=1).astype(np.float32)
        points[:,:,2] /= 255
        self.rim[indices] = points

    def _exposures(self,rgb,centre,usable,dark,*,primary=None):
        """One model supplies both the wide view and its four local crops."""
        h,w = rgb.shape[1:3]
        if primary is None:
            primary = self.model("dark" if dark else "ball")
        wide,_ = ball_features.features(rgb,centre,primary.dtype,not dark,self.kernel)
        logits = primary(wide)
        full = ops.ball_peaks(logits,h,w)
        anchor, reliable = trajectory_origin(full,h,w)
        sub = torch.stack((centre-2,centre-1,centre+1,centre+2),1).reshape(-1)
        centres = anchor.repeat_interleave(4,0)
        local,origin = ball_features.features(rgb,sub,primary.dtype,not dark,self.kernel,centres)
        logits_roi = primary(local)
        roi = ops.ball_peaks(logits_roi,160,160,roi=origin,source=(h,w))
        roi = roi.reshape(len(centre),4,8,3)
        roi = roi.masked_fill(~reliable[:,None,None,None],0)
        output = torch.cat((roi[:,:2],full[:,None],roi[:,2:]),1)
        return output.masked_fill(~usable[:,:,None,None],0)

    def _ball_tensor(self,rgb,centre,motion_valid,present):
        """Keep both numeric candidates until the 60-second appearance vote.

        The RGB model has three channels and the motion model has five.
        A decision applies to all of the opening evidence, including the
        batch on which the switch is made. Neither network changes mid-call.
        """
        if self.decided:
            valid = present if self.dark else motion_valid
            if self.graphs and len(centre)==self.batch:
                model=self.model("dark" if self.dark else "ball")
                bank=None
                if self.resident and self.kernel is not None:
                    bank=ball_features.GraphFrames(rgb)
                def analyse(primary,frames,times,validity):
                    if bank is not None:
                        frames=bank.view(frames)
                    return (self._exposures(frames,times,validity,self.dark,primary=primary),)
                result,=self.graphs.run("ball",analyse,(model,),bank.address if bank else rgb,centre,valid)
            else:
                result = self._exposures(rgb,centre,valid,self.dark)
            return result[None]
        motion = self._exposures(rgb,centre,motion_valid,False)
        dark = self._exposures(rgb,centre,present,True)
        return torch.stack((motion,dark))

    def _ball(self,rgb,centre,motion_valid,present,indices,bank):
        values=self._ball_tensor(rgb,centre,motion_valid,present)
        self._read_ball(indices,bank,values.cpu().numpy())

    def _read_ball(self,indices,bank,values):
        slots = (5*indices[:,None]+np.arange(5)).ravel()
        bank[slots] = values[0].reshape(-1,8,3)
        if self.decided:
            return
        self.alternates.append((slots,values[1].reshape(-1,8,3)))
        for name, result in zip(("motion","dark"),values,strict=True):
            x,y,q = result[:,2].transpose(2,0,1)
            ok = (y>75)&(y<423)&(x>85)&(x<884)&~((y<152)&(x>680))
            self.ball_scores[name] += int(((q*ok).max(1)>.82).sum())
        self.probes += len(indices)
        if self.probes>=360:
            self._select_ball(bank)

    def _select_ball(self,bank):
        if self.decided:
            return
        if (self.probes>=30 and self.ball_scores["motion"]<.4*self.probes and
                self.ball_scores["dark"]>max(.45*self.probes,1.8*self.ball_scores["motion"])):
            self.dark = True
            for slots,values in self.alternates:
                bank[slots] = values
        self.alternates.clear()
        self.decided = True

    @torch.inference_mode()
    def extract(self, src, mid, *, start=None, end=None, verified_live=None, progress=lambda t,n: None,
                profile=False, packet_offset=None):
        try:
            return self._extract(src,mid,start=start,end=end,verified_live=verified_live,
                                 progress=progress,profile=profile,packet_offset=packet_offset)
        finally:
            # A graph-private pool is deliberately invisible to subsequent
            # eager allocations. Retire the graph after its stream has
            # drained and trim its inactive blocks once per recording.
            # The long-lived models and activation buffer remain resident.
            if self.use_graphs:
                self.stream.synchronize()
                if self.graphs is not None:
                    self.graphs.close()
                self.graphs=None
                torch.cuda.empty_cache()

    def _extract(self, src, mid, *, start, end, verified_live, progress, profile, packet_offset):
        from contextlib import nullcontext
        from concurrent.futures import Future, ThreadPoolExecutor
        self.check()
        first = src.first if start is None else int(start)
        last = src.end if end is None else min(int(end),src.end)
        n = src.tick(last,6,first)
        if verified_live is not None and len(verified_live) != n:
            raise ValueError("Frozen mask length disagrees with source clock")
        started = time.monotonic()
        # A local excerpt already has an authenticated keyframe packet.
        # The threaded reader uses display indices, so use the demuxer
        # reader for that excerpt only, with the same inference contexts.
        decode="nv" if self.decode in ("threaded","native_threaded","dual") and packet_offset else self.decode
        out = Observations.empty(mid,n,(src.time_num,src.time_den),clock="presentation",
                                 origin_pts=first,end_pts=last,width=src.width,height=src.height,
                                 decode=decode,backend=self.backend)
        self.probe = fusion.Layout(self.layout,perspective=self.perspective)
        if self.use_graphs:
            from .graphs import FullBatches
            self.graphs=FullBatches(share_pool=self.graph_pool)
        if self.flat_glyphs:
            self.glyph_candidates = np.zeros_like(out.radar)
        if self.marker_recovery:
            self.marker_banks={p:np.zeros_like(out.radar) for p in (False,True)}
            if self.mark_aperture:
                self.aperture_banks={p:np.zeros_like(out.radar) for p in (False,True)}
        if self.edge_ball:
            self.opening = []
            self.rim = out.edge_ball = np.zeros((n,6,3),np.float32)
        if self.align_hud:
            from .hud_alignment import Alignment
            alignment = Alignment(n)
        if self.cross_ball:
            from .cross_bank import CrossBank
            crosses = CrossBank(n)
        if self.player_grid:
            from .player_grid import verified
            self.grid=verified(torch.device("cuda",torch.cuda.current_device()))
            out.meta["player_grid"]=self.grid is not None
        if self.contact_feet:
            from .contact_rois import Contacts
            contacts = Contacts(n,deferred=self.defer_feet,kernel=self.grid)
        if self.landing_marks:
            out.landing_marks=np.zeros((n,3,3),np.float32)
            out.meta["landing_marks"]={"reader":"pitch-cross-v1"}
        if self.ball_shadows:
            from .depth_readout import Shadows
            shadows=Shadows(n)
        if self.image_panels:
            panel_rows=np.zeros((n,2160),np.uint8)
        out.markers = np.zeros_like(out.bodies)
        if self.field_motion:
            from .field_motion import Motion
            out.motion = np.zeros((n,4),np.float32)
            field = (Motion(deferred=out.motion,graphs=self.graphs,batch=self.batch)
                     if self.defer_motion else Motion())
        self.ball_scores = Counter()
        self.dark = self.decided = False
        self.probes = 0
        self.alternates = []
        if self.ball_probe is not None:
            self.ball_probe.begin(n)
        previous = None
        classic = np.zeros_like(out.radar)
        body_reader=partial(_measure_bodies,arrows=self.filter_arrows,landings=self.landing_marks,
                            panels=self.image_panels,grid=self.grid,shadows=self.ball_shadows)
        blocked_count = 0
        threshold = np.iinfo(np.int64).min
        cv2.setNumThreads(1)
        if self.stream is not None:
            torch.cuda.reset_peak_memory_stats()
        heads = self.native_heads and self.names is not None and src.height > 720
        scale = None
        if self.fast_resize and (src.height,src.width)==(1080,1920):
            from .resize import verified
            scale = verified(torch.device("cuda",torch.cuda.current_device()))
        out.meta["fast_resize"] = scale is not None
        ring=FrameRing(self.batch) if self.recycle_frames else None
        if ring is not None:
            out.meta["display_slabs"]=2
        transfer=None
        if self.direct_slab and decode in ("threaded","native_threaded") and (src.height,src.width) in ((540,960),(720,1280)):
            from .overlap import SlabTransfer
            transfer=SlabTransfer()
        telemetry={} if decode=="dual" else None
        input_batches = batches(src,n,decode,self.device,first,last,self.batch,self.check,
                                retain_heads=heads,native_pairs=self.native_pairs,
                                resize_kernel=scale,packet_offset=packet_offset,ring=ring,transfer=transfer,
                                telemetry=telemetry)
        prepared=None
        if self.pre_gate:
            prepared=deferred_hud.Gate(self.board)
            input_batches=prepared.prepare(input_batches)
        with ((torch.cuda.stream(self.stream) if self.stream is not None else nullcontext()),
              (ThreadPoolExecutor(max_workers=1,thread_name_prefix="radar-rims")
               if self.decode_stream is not None else nullcontext()) as rim_worker,
              PitchLines(out.lines, self.check, distinct=self.distinct_lines) as markings,
              prefetch(input_batches, self.decode_stream, self.check,ring=ring) as frames):
            if self.shared_trt:
                out.meta["shared_trt"]=self._reserve_plans(src.height)
            if self.trt_native is not None:
                out.meta["native_runtime"]=dict(version=self.trt_native.version,sha=self.trt_native.sha)
            if self.fused and self.device == "cuda":
                self.kernel = ball_features.verified_kernel(torch.device("cuda", torch.cuda.current_device()))
            out.meta["fused_input"] = self.kernel is not None
            pitch_mask = None
            if self.pack_lines:
                from . import markings as pitch
                pitch_mask = pitch.verified(torch.device("cuda",torch.cuda.current_device()))
                out.meta["packed_lines"] = pitch_mask is not None
            if profile:
                from .timing import Timings
                trace = Timings(self.stream)
            gate = False
            delayed=None
            if self.defer_hud:
                delayed=deferred_hud.Delayed(self,out,classic,alignment,markings,pitch_mask,rim_worker)
            source=alignment.delayed(frames) if self.align_hud and delayed is None else frames
            for tick,count,rgb,times,*native in source:
                if profile:
                    trace.end("decode_resize_batch")
                progress(tick,n)
                end_tick = tick+count
                out.pts[5*tick:5*end_tick] = times[8:-8]
                centre = np.arange(count)*5+10
                probe = rgb[10:10+count*5:5]
                if prepared is not None:
                    sample,strength=prepared.take(tick,count)
                else:
                    stats,previous=deferred_hud.live_statistics(probe,previous)
                    if self.prefetch_hud:
                        sample,strength=deferred_hud.with_banner(probe,stats)
                    else:
                        sample=stats.cpu().numpy()
                if profile:
                    trace.end("live_mask")
                if self.board is not None and prepared is None:
                    self.board.add(probe,tick,sample[:,0])
                if profile:
                    trace.end("clock")
                if verified_live is None:
                    # Three 6 Hz rows per 2 Hz sample. Preserve brief cuts.
                    offset = (-tick)%3
                    gates = np.repeat(sample[offset::3,0] >= .29,3)
                    sampled = np.r_[np.full(offset,gate,dtype=bool),gates][:count]
                    gate = sampled[-1]
                    live = sampled & (sample[:,0] >= .19)
                else:
                    live = np.asarray(verified_live[tick:end_tick],bool).copy()
                live &= times[centre] != threshold
                out.live[tick:end_tick] = live
                out.cut[tick:end_tick] = (sample[:,1]>41) | ~live
                if tick == 0:
                    out.cut[0] = True
                selected = np.flatnonzero(live)
                if self.prefetch_hud:
                    delayed.advance(tick,strength)
                if not len(selected):
                    if delayed is not None:
                        delayed.add(rgb,tick,count,selected)
                    if self.field_motion:
                        field.add(rgb,times,tick,count,live,out.cut[tick:end_tick],out.bodies[tick:end_tick])
                    continue
                assign=deferred_hud.stage if self.pre_gate else torch.as_tensor
                pick = assign(selected,device=self.device)
                indices = tick+selected
                t = pick*5+10
                centres = rgb[t]
                points = centre[selected,None]+np.array([-2,-1,0,1,2])
                exists = times!=threshold
                valid = exists[points] & exists[points-3] & exists[points+3]
                motion_valid=assign(valid,device=self.device)
                present=assign(exists[points],device=self.device)
                if self.graphs and len(selected)==self.batch:
                    players,markers,*blocked=self.graphs.run("players",body_reader,(self.model("players"),),centres)
                else:
                    players,markers,*blocked=body_reader(self.model("players"),centres)
                if self.ball_shadows:
                    detector_grid=blocked.pop()
                if self.image_panels:
                    image_edges=blocked.pop()
                if self.landing_marks:
                    landing=blocked.pop()
                if profile:
                    trace.end("players_and_indicators")
                async_heads = getattr(self.names,"async_heads",False)
                stage_heads = getattr(self.names,"stage_heads",False)
                if async_heads or stage_heads:
                    self.names.add(centres,players,indices,markers,native_rgb=native[0] if native else None)
                    if profile:
                        trace.end("names_enqueue")
                if delayed is None:
                    context = rgb[0:5*(count+4):5]
                    if self.align_hud:
                        context = alignment.apply(context,tick)
                    grids,edges,keys,extra=self._radar(context,pick,indices,rim_worker)
                if self.cross_ball:
                    cross = crosses.measure(rgb,self.probe,self.graphs if count==self.batch else None)
                if not self.packed:
                    if self.cross_ball:
                        crosses.add(tick,cross.cpu().numpy())
                    if delayed is None:
                        radar,primary=self._read_radar(context,pick,indices,rim_worker,grids.cpu().numpy(),
                                   edges.cpu().numpy() if edges is not None else None,keys,extra)
                if profile:
                    trace.end("radar")
                if self.packed:
                    from .readout import Readout
                    balls=self._ball_tensor(rgb,t,motion_valid,present)
                    tensors=(players,markers,balls,*blocked)
                    if self.landing_marks:
                        tensors+=(landing,)
                    if self.image_panels:
                        tensors+=(image_edges,)
                    if delayed is None:
                        tensors+= (grids,)
                        if edges is not None:
                            tensors+= (edges,)
                    if self.cross_ball:
                        tensors+= (cross,)
                    if self.ball_shadows:
                        tensors+=(shadows.measure(detector_grid,balls),)
                    readout=Readout(self.copy_stream,*tensors)
                elif self.ball_shadows:
                    balls=self._ball_tensor(rgb,t,motion_valid,present)
                    shadows.add(indices,shadows.measure(detector_grid,balls).cpu().numpy(),self.decided)
                    self._read_ball(indices,out.ball,balls.cpu().numpy())
                else:
                    self._ball(rgb,t,motion_valid,present,indices,out.ball)
                if profile:
                    trace.end("ball")
                if stage_heads:
                    self.names.collect()
                elif self.names is not None and not async_heads:
                    if native:
                        self.names.add(centres,players,indices,markers,native_rgb=native[0])
                    else:
                        self.names.add(centres,players,indices,markers)
                if profile:
                    trace.end("names")
                if self.packed:
                    bodies,labels,values,*edge_array=readout.arrays()
                    if self.ball_shadows:
                        shadows.add(indices,edge_array.pop(),self.decided)
                    if self.cross_ball:
                        crosses.add(tick,edge_array.pop())
                    if blocked:
                        arrow_mask=edge_array.pop(0)
                    if self.landing_marks:
                        out.landing_marks[indices]=edge_array.pop(0)
                    if self.image_panels:
                        panel_rows[indices]=edge_array.pop(0)
                    if delayed is None:
                        grids=edge_array.pop(0)
                        radar,primary=self._read_radar(context,pick,indices,rim_worker,grids,
                                          edge_array[0] if edge_array else None,keys,extra)
                    self._read_ball(indices,out.ball,values)
                    out.markers[indices]=labels
                    out.bodies[indices]=bodies
                else:
                    out.markers[indices] = markers.cpu().numpy()
                    out.bodies[indices] = players.cpu().numpy()
                    if self.landing_marks:
                        out.landing_marks[indices]=landing.cpu().numpy()
                    if self.image_panels:
                        panel_rows[indices]=image_edges.cpu().numpy()
                    if blocked:
                        arrow_mask=blocked[0].cpu().numpy()
                if blocked:
                    blocked_count += int(arrow_mask.sum())
                if self.contact_feet and not self.defer_feet:
                    contacts.add(rgb,tick,indices,out,self.model("players"),
                                 None if self.decided else self.alternates[-1])
                    if profile:
                        trace.end("contact_feet")
                if self.ball_probe is not None:
                    self.ball_probe.observe(self,rgb,t,indices,valid,exists[points],out)
                    if profile:
                        trace.end("diagnostic_ball")
                arrows=arrow_mask if blocked else None
                if delayed is not None:
                    delayed.add(rgb,tick,count,selected,arrows)
                    if profile:
                        trace.end("delayed_hud")
                else:
                    if isinstance(radar,Future):
                        radar=radar.result()
                        if profile:
                            trace.end("rim_wait")
                    out.radar[indices] = radar
                    classic[indices] = primary
                if self.field_motion:
                    motion_rows = field.add(
                        rgb,times,tick,count,live,out.cut[tick:end_tick],out.bodies[tick:end_tick])
                    if not self.defer_motion:
                        out.motion[tick:end_tick] = motion_rows
                    if profile:
                        trace.end("field_motion")
                # Sample the real pitch independently every two seconds and
                # at full decision rate through a weak radar or camera cut.
                if delayed is None:
                    need=deferred_hud.line_requests(out,indices,self.distinct_lines,arrows)
                    if len(need):
                        frames_for_lines = centres if len(need)==len(centres) else centres[
                            torch.as_tensor(need,device=self.device)]
                        deferred_hud.send_lines(indices[need],frames_for_lines,markings,pitch_mask,self.grid)
                if self.defer_feet:
                    contacts.add(rgb,tick,indices,out,self.model("players"),
                                 None if self.decided else self.alternates[-1])
                    if profile:
                        trace.end("contact_feet")
                if profile:
                    trace.end("transfer_and_lines")
            if delayed is not None:
                delayed.finish()
                out.meta["delayed_hud"]=True
                if self.prefetch_hud:
                    out.meta["prefetch_hud"]=delayed.transfers
            if self.defer_motion:
                field.finish()
            if self.defer_feet:
                contacts.flush()
            if self.names is not None:
                out.reads = self.names.finish()
                if getattr(self.names,"async_heads",False) or getattr(self.names,"stage_heads",False):
                    out.meta["head_readout"] = self.names.head_timings()
            if self.stream is not None:
                self.stream.synchronize()
            if profile:
                trace.end("flush")
        if transfer is not None:
            out.meta["slab_transfer"]={"direct":transfer.staged,"fallback":transfer.copied}
        if prepared is not None:
            if prepared.next!=n or prepared.rows:
                raise ValueError("Incomplete live decision queue")
            out.meta["producer_gate"]=True
        if telemetry is not None:
            out.meta["feeder"]=telemetry
        if self.graphs:
            out.meta["graph_batches"]=self.graphs.report()
            if self.graph_pool:
                out.meta["graph_stream_pools"]=len(self.graphs.pools)
            out.meta["resident_ball"]=self.resident and self.kernel is not None
        if self.distinct_lines:
            out.meta["distinct_lines"]=True
        if self.filter_arrows:
            out.meta["blocked_arrows"]=blocked_count
        self._select_ball(out.ball)
        self.probe.apply(out.radar,classic)
        if self.edge_ball:
            for indices,rim in self.opening:
                self._margins(indices,rim)
            self.opening.clear()
            self.rim = None
        if self.align_hud:
            out.radar[~alignment.valid] = 0
            classic[~alignment.valid] = 0
            if self.edge_ball:
                out.edge_ball[~alignment.valid] = 0
            out.meta["hud_alignment"] = alignment.report()
        out.radar=fusion.fuse(classic,out.radar)
        if self.board is not None:
            self.board.finish(out,freeze=verified_live is not None)
        if self.cross_ball:
            crosses.finish(out,self.probe.tilted(self.probe.chosen),alignment)
        if self.contact_feet:
            contacts.finish(out,self.dark)
        if self.marker_recovery:
            from .marker_recovery import recover
            measured=self.marker_banks[self.probe.tilted(self.probe.chosen)]
            self.marker_banks.clear()
            usable=alignment.valid & out.live & (out.pts[2::5]!=threshold)
            measured[~usable]=0
            if self.keeper_marks:
                from .keeper_marks import select
                extra={}
                if self.mark_aperture:
                    selected=self.aperture_banks[self.probe.tilted(self.probe.chosen)]
                    self.aperture_banks.clear()
                    selected[~usable]=0
                    retained=selected.any(2)
                    if not np.array_equal(selected[retained],measured[retained]):
                        raise ValueError("Shape check changed a candidate location")
                    extra["aperture"]=selected
                    extra["extended"]=self.extended_aperture
                out.keeper_marks,out.meta["keeper_marks"]=select(
                    out.radar.copy(),measured.copy(),usable.copy(),out.cut.copy(),**extra)
                expected="ring-triangle-v2" if self.extended_aperture else "ring-triangle-v1"
                if self.mark_aperture and out.meta["keeper_marks"].get("aperture")!=expected:
                    raise ValueError("Missing goal-area shape provenance")
                if out.keeper_marks[~usable].any():
                    raise ValueError("Unregistered goal-area symbol")
            # Keep auxiliary evidence separate from the primary HUD and
            # from the clocks used to decide what belongs to this match.
            out.glyphs,out.meta["marker_recovery"]=recover(
                out.radar.copy(),measured,usable,out.cut.copy())
            out.glyphs[~usable]=0
            out._check_glyphs()
        if self.flat_glyphs and self.probe.chosen=="triangles":
            from .glyphs import recover
            if self.align_hud:
                self.glyph_candidates[~alignment.valid]=0
            out.radar,out.meta["flat_glyphs"]=recover(
                out.radar,self.glyph_candidates,out.live,out.cut)
        # A visible name on an interstitial is not a match observation.
        out.reads = [row for row in out.reads if out.live[row["tick"]]]
        if self.names is not None and getattr(self.names,"status_enabled",False):
            from .name_reader import status_reads
            from .observations import status_rows
            rows=status_rows(status_reads(self.names),len(out.live))
            rows=[r for r in rows if out.live[r["tick"]]]
            if rows:
                out.meta["status"]=rows
        if self.edge_ball:
            out.edge_ball[~out.live] = 0
            out.meta["restart_candidates"] = int((out.edge_ball[:,:,2]>0).any(1).sum())
        if profile:
            trace.end("fusion_and_clock_finish")
            out.meta["timings"] = trace.summary()
        out.cut[1:] |= ~out.live[:-1]
        if self.image_panels:
            from .panels import detect, VERSION
            usable=out.live & (out.pts[2::5]!=threshold)
            out.image_panels=detect(panel_rows,usable,out.cut,out.motion)
            out.meta["image_panels"]={"reader":VERSION}
            out.meta["panel_ticks"]=int(out.image_panels.any(1).sum())
            if profile:
                trace.end("camera_panels")
        if self.perspective:
            out.meta["radar_reader"]=self.probe.reader(self.probe.chosen)
            out.meta["trapezoid_votes"]=sum(row[1] for row in self.probe.edges)
        layout="tilted" if self.probe.tilted(self.probe.chosen) else self.probe.chosen
        out.meta.update(layout=layout,packed_readout=self.packed,
                        radar_support=self.probe.scores,model="dark" if self.dark else "motion",
                        ocr_crops=getattr(self.names,"count",0),ocr_reads=len(out.reads),
                        extra_crops=getattr(self.names,"extra_crops",0),
                        extra_reads=getattr(self.names,"extra_reads",0),
                        panel_crops=getattr(self.names,"panel_crops",0),
                        appearance_probes=dict(self.ball_scores),missing_pts=int(np.sum(out.pts==threshold)),
                        seconds=round(time.monotonic()-started,4),live_ticks=int(out.live.sum()),
                        peak_reserved=torch.cuda.max_memory_reserved() if self.stream is not None else 0)
        out.seal_keeper_marks()
        if self.landing_marks:
            out.landing_marks[~out.live|(out.pts[2::5]==threshold)]=0
            out.seal_landing()
        if self.image_panels:
            out.seal_image_panels()
        if self.ball_shadows:
            shadows.finish(out,self.dark)
        progress(n,n)
        return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--video",type=Path,required=True)
    cli.add_argument("--match",type=int,required=True)
    cli.add_argument("--backend",choices=("cpu","trt","auto","torch"),default="auto")
    cli.add_argument("--decode",choices=("auto",*decoder.BACKENDS),default="auto")
    cli.add_argument("--layout",default="auto",choices=("auto","discs","triangles","white","tilted"))
    cli.add_argument("--seconds",type=float)
    cli.add_argument("--start",type=float,default=0.)
    cli.add_argument("--out",type=Path)
    args = cli.parse_args()
    pulse()
    torch.set_num_threads(2)
    src = decoder.inspect(args.video)
    runner = Extractor(args.backend,args.decode,layout=args.layout)
    result = runner.extract(src,args.match,start=src.timestamp(args.start),
                            end=src.timestamp(args.start+args.seconds) if args.seconds else None)
    if args.out:
        result.save(args.out)
    print(json.dumps(result.meta),flush=True)
    print("bodies",int((result.bodies[:,:,3]>=.35).sum()),"radar",int(
        (result.radar[:,:,2:4].max(2)>=170).sum()),"frames with ball",int(
        (result.ball[:,:,2].max(1)>.55).sum()),"/",len(result.ball))
