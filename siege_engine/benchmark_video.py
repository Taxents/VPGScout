"""Reproduce sensor extraction on an exact public development range.

The database is read-only. Source media lives only inside recording(), while
numeric diagnostics are kept in a new lab directory. Timing excludes solving,
publication and queue wait. The first run includes lazy network loading.
"""
from argparse import ArgumentParser
from contextlib import closing, ExitStack, nullcontext
import cProfile
import json
from pathlib import Path
import time

import numpy as np
import psutil
import torch

from .media import public_vod
from .store import connect, context
from .vision import board, decoder, extractor, name_reader
from .vision.observations import Observations


LAB = Path(__file__).resolve().parents[1] / "siege-studio/validation/engine-v3-20261214"


class Guard:
    """Keep process visibility and memory checks active during profiling."""
    def __init__(self):
        self.next = 0.
        self.rss = 0
        self.process = psutil.Process()

    def __call__(self):
        if time.monotonic() >= self.next:
            extractor.pulse()
            self.rss = max(self.rss, self.process.memory_info().rss)
            self.next = time.monotonic() + .25


def compare(obs, reference):
    n = len(obs.live)
    if obs.meta["origin_pts"] != reference.meta["origin_pts"] or n > len(reference.live):
        raise ValueError("Mismatched presentation range")
    changes = {}
    for key in ("pts", "live", "cut", "bodies", "markers", "ball", "radar", "lines",
                "motion", "edge_ball", "cross_ball", "glyphs", "contact_feet", "keeper_marks",
                "landing_marks", "image_panels", "ball_shadows"):
        a = getattr(obs, key, None)
        b = getattr(reference, key, None)
        if a is None or b is None:
            continue
        changes[key] = int((a != b[:len(a)]).reshape(len(a), -1).any(1).sum())
    return changes


def hud_diagnostics(dest, part, ticks, pulse):
    """Keep only an explicitly requested small HUD crop, on the same PTS grid."""
    import cv2
    requested=set(ticks)
    if len(requested)>20 or min(requested)<0:
        raise ValueError("Choose at most 20 radar samples")
    with closing(decoder.frames(part.src,start=part.start,end=part.end,pulse=pulse)) as rows:
        for frame in rows:
            tick, phase = divmod(frame.tick,5)
            if phase!=2 or tick not in requested:
                continue
            image=cv2.resize(frame.rgb,(1280,720),interpolation=cv2.INTER_LINEAR)
            if not cv2.imwrite(str(dest/f"hud-{tick}.png"),image[470:714,483:797,::-1]):
                raise OSError("Cannot write radar diagnostic")
            requested.remove(tick)
            if not requested:
                return
    print("No selected source frame for radar samples",sorted(requested))


def pitch_diagnostics(dest,part,obs,ticks,pulse):
    """Local, downscaled visual checks from requested measurement timestamps."""
    import cv2
    requested=sorted(set(ticks))
    if not requested or len(requested)>20 or min(requested)<0 or max(requested)>=len(obs.live):
        raise ValueError("Choose at most 20 valid pitch samples")
    pending={int(obs.pts[5*t+2]):t for t in requested if obs.pts[5*t+2]>=part.start}
    while pending:
        start=min(pending)
        stop=min(part.end,start+max(1,round(16*part.src.time_den/part.src.time_num)))
        pts={p:t for p,t in pending.items() if p<stop}
        with closing(decoder.frames(part.src,start=start,end=stop,hz=120,pulse=pulse)) as rows:
            for frame in rows:
                tick=pts.pop(frame.pts,None)
                if tick is not None:
                    image=cv2.resize(frame.rgb,(800,450),interpolation=cv2.INTER_AREA)
                    if not cv2.imwrite(str(dest/f"pitch-{tick}.jpg"),image[:,:,::-1],
                                       [cv2.IMWRITE_JPEG_QUALITY,94]):
                        raise OSError("Cannot write pitch diagnostic")
                if not pts:
                    break
        if pts:
            raise ValueError("Cannot verify selected pitch timestamps")
        pending={p:t for p,t in pending.items() if p>=stop}


def reference(opts):
    """Resolve the original observation, authenticated roster and source interval."""
    if opts.source_queue is None and opts.job is None:
        prior=Observations.load(LAB / "full03" / f"{opts.mid}.npz")
        with closing(connect(LAB / "provider02/vpg_intelligence.sqlite", read_only=True)) as db:
            ctx=context(db,opts.mid)
            table,verified=name_reader.aliases(db,ctx)
        return prior,ctx,table,verified,None,None
    if not opts.source_queue or not opts.job:
        raise ValueError("Both --source-queue and --job are required")
    from .benchmark_rescore import single,inventory,checked
    root=single(LAB,opts.source_queue)
    entries=json.loads((root/"measurements/inputs.json").read_bytes())
    rows=[json.loads(line) for line in (root/"jobs.jsonl").read_text().splitlines()]
    jobs=inventory(rows,entries)
    selected=[r for r in entries if r["job"]==opts.job and r["mid"]==opts.mid]
    if len(selected)!=1:
        raise ValueError("Missing or ambiguous source job")
    with closing(connect(root/"data/vpg_intelligence.sqlite",read_only=True)) as db:
        ctx,prior,params,_=checked(db,root,selected[0],jobs[opts.job])
        table,verified=name_reader.aliases(db,ctx)
        spec=json.loads(db.execute("SELECT spec_json FROM studio_video_jobs WHERE id=?",
                                   (opts.job,)).fetchone()[0])
    if "segments" in prior.meta:
        raise ValueError("Choose one continuous source for capture comparison")
    return prior,ctx,table,verified,spec,params[2]


def source(prior,spec,expected,seconds,dest,guard):
    start=prior.meta["start_us"]/1e6
    if not spec or spec["source_type"]=="twitch_vod":
        return public_vod.recording(prior.meta["vod"],start,seconds,base=dest,pulse=guard)
    if spec["source_type"]!="local_file":
        raise ValueError("Unsupported recording")
    path=Path(spec["path"])
    if not path.resolve(strict=True).is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Keep local replay inside the development workspace")
    src=decoder.inspect(path)
    if decoder.fingerprint(src,guard)!=expected:
        raise ValueError("Local recording changed")
    return nullcontext(public_vod.Recording(src,src.timestamp(start),src.timestamp(start+seconds),
                                           0,expected,"",src.path.stat().st_size))


def run(opts):
    if opts.ocr_confirm and not opts.ocr_plan:
        raise ValueError("--ocr-confirm requires --ocr-plan")
    if opts.resident and not (opts.graphs and opts.fused):
        raise ValueError("--resident needs --graphs and --fused")
    if opts.activity_sha256 and opts.repeat != 1:
        raise ValueError("Trace exactly one run per process")
    if opts.async_heads and opts.stage_heads:
        raise ValueError("Choose only one head readout schedule")
    if (opts.async_heads or opts.stage_heads) and (not opts.fast_heads or opts.recapture or opts.native_pairs
                             or opts.status or opts.no_names):
        raise ValueError("The chosen head schedule needs a single primary --fast-heads reader")
    if opts.ocr_plan and any((opts.ocr_corpus,opts.recapture,opts.native_pairs,
                              opts.no_names,opts.hud_only,opts.status)):
        raise ValueError("The GPU OCR candidate requires an independent single-read trial")
    if opts.ocr_corpus and (opts.no_names or opts.hud_only):
        raise ValueError("An OCR corpus requires a full extraction with the name reader")
    dest = LAB / opts.name
    if dest.resolve().parent != LAB or opts.mid == 1658021:
        raise ValueError("Choose a new lab directory and an eligible development source")
    dest.mkdir(exist_ok=False)
    guard = Guard()
    guard()
    torch.set_num_threads(2)
    prior,ctx,table,verified,spec,expected = reference(opts)
    vod = prior.meta.get("vod")
    seconds = opts.seconds or len(prior.live) / 6
    if not (0 < seconds <= len(prior.live) / 6):
        raise ValueError("The reference does not cover this duration")
    started = time.monotonic()
    with source(prior,spec,expected,seconds,dest,guard) as part:
        src = part.src
        if expected and not opts.seconds and part.sha!=expected:
            raise ValueError("Recording content changed")
        result = dict(match=opts.mid, seconds=seconds, vod=vod, source=part.sha,
                      fetch_s=round(time.monotonic()-started, 4), media_bytes=part.bytes,
                      resolution=[src.width, src.height], rate=[src.rate_num, src.rate_den],
                      source_queue=opts.source_queue,job=opts.job,roster_sha=ctx["sha"],runs=[])
        print(result, flush=True)
        if opts.hud_ticks:
            hud_diagnostics(dest, part, opts.hud_ticks, guard)
        if opts.hud_only:
            if not opts.hud_ticks:
                raise ValueError("Radar sample ticks required")
            return result
        boot = time.monotonic()
        trt_native=None
        if opts.profile_plans:
            from .vision import deployment
            if opts.bridge_sha256:
                raise ValueError("Use either the staged profile or a separate bridge")
            profile_assets=deployment.open_profile()
            if profile_assets is None:
                raise ValueError("Requested versioned detector package unavailable")
            trt_native=profile_assets.native
            result["vision_package"]=deployment.SHA
        elif opts.bridge_sha256:
            from .vision.native10 import Native
            trt_native=Native(LAB/"profiling10",opts.bridge_sha256)
        runner = extractor.Extractor(batch=opts.batch, check=guard, decode=opts.decode,
                                     field_motion=opts.field_motion, overlap=opts.overlap, fused=opts.fused,
                                     native_heads=opts.native_heads, align_hud=opts.align_hud,
                                     edge_ball=opts.edge_ball,cross_ball=opts.cross_ball,
                                     flat_glyphs=opts.flat_glyphs,graphs=opts.graphs,
                                     graph_pool=getattr(opts,"graph_pool",False),
                                     pre_gate=getattr(opts,"pre_gate",False),
                                     defer_feet=getattr(opts,"defer_feet",False),
                                     player_grid=getattr(opts,"player_grid",False),
                                     ball_shadows=getattr(opts,"ball_shadows",False),
                                     fast_resize=opts.fast_resize, native_pairs=opts.native_pairs, packed=opts.packed,
                                     resident=opts.resident, distinct_lines=opts.distinct_lines,
                                     defer_motion=opts.defer_motion,perspective=opts.perspective,
                                     filter_arrows=opts.filter_arrows,pack_lines=opts.pack_lines,
                                     shared_trt=opts.shared_trt,trt_native=trt_native,
                                     marker_recovery=opts.marker_recovery,contact_feet=opts.contact_feet,
                                     activation_mib=opts.activation_mib,defer_hud=opts.defer_hud,
                                     prefetch_hud=opts.prefetch_hud,
                                     recycle_frames=opts.recycle_frames,direct_slab=opts.direct_slab,
                                     fuse_reference=opts.fuse_reference,keeper_marks=opts.keeper_marks,
                                     mark_aperture=opts.mark_aperture,landing_marks=opts.landing_marks,
                                     extended_aperture=getattr(opts,"extended_aperture",False),
                                     image_panels=getattr(opts,"image_panels",False))
        result["initialization_s"]=round(time.monotonic()-boot,4)
        if opts.panel_ball or opts.alternate_ball:
            from .vision.ball_probe import BallProbe
            runner.ball_probe=BallProbe(alternate=opts.alternate_ball,panel=opts.panel_ball)
        if opts.decode_only:
            start = time.monotonic()
            pts = np.full(round(seconds * 30), np.iinfo(np.int64).min, np.int64)
            with torch.cuda.stream(runner.stream):
                for f in decoder.frames(src, backend=runner.decode, start=part.start, end=part.end,
                                        pulse=guard):
                    if f.tick < len(pts):
                        pts[f.tick] = f.pts
                runner.stream.synchronize()
            result.update(decode_sec=round(time.monotonic()-start, 4),
                          pts_changed=int((pts != prior.pts[:len(pts)]).sum()))
            print("decode", result["decode_sec"], "PTS changes", result["pts_changed"], flush=True)
        model = None
        for i in range(opts.repeat):
            guard()
            corpus = None
            if opts.ocr_corpus and i == 0:
                from .vision.ocr_corpus import Capture
                corpus = Capture(dest / "ocr", mid=opts.mid, vod=vod, start_us=prior.meta["start_us"],
                                 source_sha=part.sha, roster_sha=ctx["sha"])
            start = time.monotonic()
            with ExitStack() as stack:
                if opts.gpu_memory:
                    from .validation.gpu_memory import MemoryMeter
                    meter=stack.enter_context(MemoryMeter())
                if opts.activity_sha256:
                    from .validation.gpu_activity import Activity
                    trace = stack.enter_context(Activity(LAB,opts.activity_sha256))
                runner.board = board.Board(ctx["teams"], ctx["score"], tags=prior.meta["board"]["scoreboard"])
                stack.callback(runner.board.close)
                if not opts.no_names:
                    runner.names = name_reader.NameReader(table, verified, model=model, device=runner.device,
                                                           trt_native=trt_native,
                                                           check=guard,corpus=corpus,**({"status":True} if opts.status else {}),
                                                           **({"fast_heads":True} if opts.fast_heads else {}),
                                                           **({"async_heads":True} if opts.async_heads else {}),
                                                           **({"stage_heads":True} if opts.stage_heads else {}),
                                                           **({"candidate":tuple(opts.ocr_plan)+tuple(opts.ocr_confirm or ())}
                                                              if opts.ocr_plan else {}),
                                                           **({"recapture":True} if opts.recapture or opts.native_pairs else {}))
                    model = runner.names.model
                    stack.callback(runner.names.close)
                if opts.profile_cpu and i == opts.repeat-1:
                    profile = stack.enter_context(cProfile.Profile())
                obs = runner.extract(src, opts.mid, start=part.start, end=part.end, profile=opts.profile)
            total = time.monotonic() - start
            if opts.allocator and runner.stream is not None:
                from .validation.gpu_memory import snapshot
                result.setdefault("allocator",[]).append(snapshot())
            if opts.activity_sha256:
                result["gpu_activity"] = trace.summary
            if opts.profile_cpu and i == opts.repeat-1:
                profile.dump_stats(str(dest / "extract.prof"))
            obs.meta.update(vod=vod, start_us=prior.meta["start_us"])
            if not opts.no_names:
                obs.meta["vocabulary_sha"]=name_reader.vocabulary_sha(table,verified)
            if corpus is not None:
                result["ocr_corpus"] = corpus.finish(obs)
            output = dest / f"{opts.mid}-{i}.npz"
            obs.save(output)
            if opts.flat_glyphs and obs.meta["layout"]=="triangles":
                with (dest/f"{opts.mid}-{i}-glyphs.npy").open("xb") as file:
                    np.save(file,runner.glyph_candidates,allow_pickle=False)
            checked = Observations.load(output)
            summary = {k:v for k,v in checked.meta.items() if k not in ("board","status")}
            from .tracking.timeline import checksum
            summary["measurements_sha"]=checksum(output)
            summary["status_reads"]=len(checked.meta.get("status",()))
            if runner.ball_probe is not None:
                summary["panel_probes"]=runner.ball_probe.save(output,checked)
            summary.update(total_s=round(total,4), clock_qualified=checked.meta["board"]["qualified"],
                           changed_rows=compare(checked, prior), peak_sampled_rss=guard.rss)
            summary["including_init_s"]=round(total+(result["initialization_s"] if i==0 else 0.),4)
            if opts.gpu_memory:
                memory=meter.report()
                with (dest/f"gpu-memory-{i}.json").open("x") as f:
                    json.dump(memory.pop("samples"),f)
                summary["process_gpu_memory"]=memory
            result["runs"].append(summary)
            print(json.dumps(summary), flush=True)
        if opts.pitch_ticks:
            pitch_diagnostics(dest,part,checked,opts.pitch_ticks,guard)
    if any(dest.glob("studio-vod-*")):
        raise RuntimeError("Temporary media was not released")
    (dest/"result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if any(r["changed_rows"]["pts"] for r in result["runs"]):
        raise AssertionError("Presentation timestamps changed")
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--name", required=True)
    cli.add_argument("--mid", type=int, default=1664573)
    cli.add_argument("--source-queue",help="Completed audited development run with retained measurements")
    cli.add_argument("--job",type=int,help="Exact source job within the development run")
    cli.add_argument("--seconds", type=int)
    cli.add_argument("--batch", type=int, default=9)
    cli.add_argument("--gpu-memory",action="store_true",help="Sample process GPU memory on Windows")
    cli.add_argument("--activation-mib",type=int,default=0,help="Cap shared activation storage with shape checks")
    cli.add_argument("--defer-hud",action="store_true",help="Retain 6 Hz images only for the banner vote")
    cli.add_argument("--prefetch-hud",action="store_true",help="Schedule locked HUD measurements at the live vote")
    cli.add_argument("--recycle-frames",action="store_true",help="Reuse two retired device slabs on the decode stream")
    cli.add_argument("--direct-slab",action="store_true",help="Pack eligible decoder surfaces into their display slots")
    cli.add_argument("--allocator",action="store_true",help="Inspect retained segments at a job boundary")
    cli.add_argument("--shared-trt",action="store_true",help="Share one ordered TensorRT activation buffer")
    cli.add_argument("--bridge-sha256",help="Use the local integrity-pinned TensorRT 10 C runtime")
    cli.add_argument("--profile-plans",action="store_true",help="Use the staged ABI and validated detector profiles")
    cli.add_argument("--fuse-reference",action="store_true",help="Combine reference normalization and SiLU in half precision")
    cli.add_argument("--repeat", type=int, choices=range(1,6), default=1)
    cli.add_argument("--decode", choices=decoder.BACKENDS, default="nv")
    cli.add_argument("--decode-only", action="store_true", help="Time a separate decode pass first")
    cli.add_argument("--no-names", action="store_true")
    cli.add_argument("--ocr-confirm",nargs=2,type=Path,metavar=("WEIGHTS","DIRECTORY"),
                     help="Require a second model to support the complete account on the same crop")
    cli.add_argument("--ocr-plan", nargs=2, type=Path, metavar=("WEIGHTS","DIRECTORY"),
                     help="Measure the private GPU OCR candidate in isolation")
    cli.add_argument("--ocr-corpus", action="store_true",
                     help="Save private time-bound nameplate strips and teacher votes for the first run")
    cli.add_argument("--status", action="store_true",help="Assess team-panel corroboration of overhead cues")
    cli.add_argument("--recapture", action="store_true",help="Verify isolated readings on independently measured neighbours")
    cli.add_argument("--native-pairs", action="store_true",help="Recapture from original resolution when available")
    cli.add_argument("--panel-ball",action="store_true",help="Audit a second crop around moving image peaks below the HUD")
    cli.add_argument("--alternate-ball",action="store_true",help="Store the unselected ball model's measurements separately")
    cli.add_argument("--field-motion", action="store_true")
    cli.add_argument("--overlap", action="store_true")
    cli.add_argument("--fused", action="store_true")
    cli.add_argument("--native-heads", action="store_true")
    cli.add_argument("--fast-heads", action="store_true",help="Measure the private head crop candidate")
    cli.add_argument("--async-heads", action="store_true",help="Overlap localized name evidence with the next batch")
    cli.add_argument("--stage-heads", action="store_true",help="Collect name evidence while BallNet is running")
    cli.add_argument("--mark-aperture", action="store_true",help="Verify goal-area symbols on the original HUD")
    cli.add_argument("--extended-aperture", action="store_true",help="Fit dark triangles and extended amber silhouettes")
    cli.add_argument("--landing-marks",action="store_true",help="Read full-camera pitch reticles near high balls")
    cli.add_argument("--image-panels",action="store_true",help="Detect fixed obstructing panels on the camera image")
    cli.add_argument("--align-hud", action="store_true")
    cli.add_argument("--edge-ball", action="store_true")
    cli.add_argument("--cross-ball", action="store_true",help="Measure the registered HUD cross at 30 Hz")
    cli.add_argument("--marker-recovery",action="store_true",help="Record supplementary calibrated player glyphs")
    cli.add_argument("--keeper-marks",action="store_true",help="Retain isolated source-clocked goal-area symbols")
    cli.add_argument("--contact-feet",action="store_true",help="Measure 15 Hz camera feet in observed ball regions")
    cli.add_argument("--pack-lines",action="store_true",help="Return binary pitch marks to the Hough worker")
    cli.add_argument("--flat-glyphs", action="store_true")
    cli.add_argument("--graphs", action="store_true")
    cli.add_argument("--graph-pool",action="store_true",help="Reuse CUDA graph scratch within each inference stream")
    cli.add_argument("--pre-gate",action="store_true",help="Prepare the next live, clock and HUD votes on the decode stream")
    cli.add_argument("--defer-feet",action="store_true",help="Read compact contact measurements in groups of up to 24 calls")
    cli.add_argument("--player-grid",action="store_true",help="Use the verified device player and pitch resampler")
    cli.add_argument("--ball-shadows",action="store_true",help="Measure candidate turf shadows at each observed ball peak")
    cli.add_argument("--packed", action="store_true",help="Overlap packed detector output on an independent stream")
    cli.add_argument("--fast-resize", action="store_true")
    cli.add_argument("--hud-ticks",type=int,nargs="+")
    cli.add_argument("--hud-only",action="store_true")
    cli.add_argument("--pitch-ticks",type=int,nargs="+")
    cli.add_argument("--profile", action="store_true")
    cli.add_argument("--profile-cpu", action="store_true")
    cli.add_argument("--resident",action="store_true",help="Reference the decoded batch during graph replay")
    cli.add_argument("--defer-motion",action="store_true",help="Read compact field-motion peaks in bounded groups")
    cli.add_argument("--distinct-lines",action="store_true",help="Favor separate pitch markings under the per-frame cap")
    cli.add_argument("--perspective",action="store_true",help="Measure the HUD geometry independently of marker style")
    cli.add_argument("--filter-arrows",action="store_true",help="Suppress proven pairs of offscreen direction symbols")
    cli.add_argument("--activity-sha256",help="Validate and activate the optional CUDA 12.8 activity recorder")
    run(cli.parse_args())
