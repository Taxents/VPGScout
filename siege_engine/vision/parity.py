"""Reproducible, offline detector comparison and source-clock regression."""
import argparse
from collections import deque
import json
from pathlib import Path
import time

import cv2
import numpy as np
import torch
from torch.nn import functional as F

from . import decoder
from .trt_runtime import Detector, MODELS, RADAR, ROOT, SHAPES, reference
from siege_ai_v2.gpu_bench import guard
from siege_ai_v2.pixel_evidence import restore_hud
from siege_ai_v2.temporal_ball import features


def clock_check(path):
    s = decoder.inspect(path)
    samples = {}
    timings = {}
    times = {}
    for key in ("nv", "av", "again"):
        guard()
        start = time.monotonic()
        times[key] = []
        samples[key] = []
        locked = []
        for f in decoder.frames(s, backend="nv" if key != "av" else "av", pulse=guard):
            times[key].append((f.tick, f.pts))
            if f.tick % 210 == 0:
                locked.append(f.rgb)
        if key != "av":
            torch.cuda.synchronize()
        timings[key] = time.monotonic() - start
        for image in locked:
            samples[key].append(image.cpu().numpy() if key != "av" else image)
    if times["av"] != times["nv"] or times["nv"] != times["again"] or not times["nv"]:
        raise AssertionError("Mismatched presentation time stamps")
    if s.rate_num == 30 * s.rate_den and len(times["nv"]) != s.tick(s.end):
        raise AssertionError("Missing or repeated nominal frames")
    if not np.array_equal(samples["nv"], samples["again"]):
        raise AssertionError("Recycled or non-deterministic NVDEC image")
    mae = [np.abs(a.astype(np.float32) - b).mean()
           for a, b in zip(samples["av"], samples["nv"], strict=True)]
    if max(mae) > 5.0:
        raise AssertionError(f"Colour or alignment differs by {max(mae)} levels")
    keys = list(decoder.keyframes(s))
    if len(keys) >= 3:
        p, i, _ = keys[2]
        frames = decoder.frames(s, backend="nv", start=p, end=p + s.time_den // 4, packet_offset=i)
        if next(frames).pts != p:
            raise AssertionError("Indexed seek lost a frame")
        frames.close()
    return dict(file=s.path.name, frames=len(times["nv"]), timebase=[s.time_num, s.time_den],
                keyframes=len(keys), first=times["nv"][0][1], last=times["nv"][-1][1],
                times=timings, pts_mismatches=0, max_rgb_mae=float(max(mae)))


def examples(path, count):
    s = decoder.inspect(path)
    window = deque(maxlen=21)
    distance = max(25, int(s.seconds * 30 / (count + 1)))
    for f in decoder.frames(s, backend="av", pulse=guard):
        window.append(f.rgb[:, :, ::-1].copy())
        if len(window) == 21 and f.tick % distance == 0:
            yield [window[t] for t in (0, 5, 7, 10, 13, 15, 20)]
            count -= 1
            if count <= 0:
                return


def make_batch(name, h, w, items):
    data = []
    for row in items:
        if name == "classic":
            data.append(restore_hud(row[3]))
            continue
        if name in RADAR:
            data.append(np.dstack([restore_hud(row[i]) for i in (0, 1, 3, 5, 6)]))
            continue
        def scale(im):
            if w == h:
                ih, iw = im.shape[:2]
                top, left = (ih - h) // 2, (iw - w) // 2
                return im[top:top + h, left:left + w]
            return cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA)
        data.append(features(*(scale(row[i]) for i in (2, 3, 4))) if name == "ball" else scale(row[3]))
    x = torch.from_numpy(np.stack(data)).to("cuda").half().permute(0, 3, 1, 2)
    if name == "ball":
        return (x - x.new_tensor([112,112,112,16,16])[None, :, None, None]) / 64
    return (x - (90 if name in (*RADAR, 'classic') else 112)) / 64


def heat(name, output):
    if name=="classic":
        p=output.float().softmax(1)
        return torch.maximum(p[:,4:].sum(1),p[:,1:4].amax(1))
    if name in (*RADAR, 'classic'):
        return output.float().softmax(1)[:, 1:].amax(1)
    return output[:, 0].float().sigmoid()


def peaks(y, name, output):
    # Apply the same border exclusions as the reference before ranking.
    n, h, w = y.shape
    if name in (*RADAR, 'classic'):
        k, size = 56, 5
    elif name == "players":
        k, size = 48, 3
        y[:, :3] = y[:, -3:] = 0
        y[:, :, :3] = y[:, :, -3:] = 0
    else:
        k, size = 8, 5
        if w != h:
            y[:, :int(.06*h)] = 0
            y[:, int(.95*h):] = 0
            y[:, :int(.15*h), :int(.18*w)] = 0
            y[:, int(.86*h):, :int(.27*w)] = 0
            y[:, int(.86*h):, int(.73*w):] = 0
        else:
            y[:, :6] = y[:, -6:] = 0
        y[:, :, :6] = y[:, :, -6:] = 0
    maxima = F.max_pool2d(y[:, None], size, 1, size//2)[:, 0] == y
    scores, idx = (maxima * y).flatten(1).topk(k)
    xy = torch.stack((idx % y.size(-1), idx // y.size(-1)), dim=-1).float()
    if name in (*RADAR, 'classic'):
        x, u = xy.unbind(-1)
        scores[(x < 13) | (x > 210) | (u < 11) | (u > 116)] = 0
    if name == "players":
        delta = output[:,1:].float().flatten(2).gather(2, idx[:,None].expand(-1,3,-1))
        dx, dy, z = delta.unbind(1)
        height = z*20+35
        xy[:,:,0] += dx
        xy[:,:,1] += dy + height/8
        x, u = (xy*4).unbind(-1)
        scores[(x < 5)|(x >= w*4 - 5)|(u < 55)|(u >= h*4-38)|(height <= 15)|(height >= 90)] = 0
    return scores, xy


def compare(name, expected, actual):
    # Compare detections as sets, since equally good peaks can exchange ranks.
    a, b = heat(name, expected), heat(name, actual)
    scores, xy = peaks(a, name, expected)
    other, uv = peaks(b, name, actual)
    stride = 1 if name in (*RADAR, 'classic') else 4 if name == "players" else 2
    distance = torch.cdist(xy, uv, compute_mode="donot_use_mm_for_euclid_dist") * stride
    results = []
    for dist, left, right in ((distance, scores, other), (distance.transpose(1,2), other, scores)):
        error, idx = dist.min(-1)
        delta = (left - right.gather(1, idx)).abs()
        valid = left >= (.35 if name == "players" else (.2 if name in (*RADAR, 'classic') else .25))
        values = torch.stack((error, delta), -1)[valid]
        results.append(values)
    observed = torch.cat(results)
    return dict(peaks=int((scores >= .25).sum()), error_px=float(observed[:,0].max()) if
                len(observed) else None, score=float(observed[:,1].max()) if len(observed) else None,
                outliers=int(((observed[:,0] > 1.5) | (observed[:,1] > .02)).sum()),
                max_pixel_delta=float((a-b).abs().amax()))


@torch.inference_mode()
def parity(path, count=12):
    items = list(examples(path, count))
    if not items or len(items)!=count:
        raise ValueError("Not enough complete windows")
    result = {}
    for name in MODELS:
        if name == "ocr":
            continue
        model, plan = reference(name), Detector(name, "trt")
        for h, w, *_ in SHAPES[name]:
            guard()
            key = f"{name}-{w}x{h}"
            x = make_batch(name, h, w, items)
            y = torch.cat([model(piece) for piece in x.split(4)])
            z = plan(x)
            other = plan(x)
            if not torch.equal(z, other):
                raise AssertionError("Non-deterministic output " + key)
            result[key] = compare(name, y, z)
            print(key, result[key], flush=True)
            del x, y, z, other
    return result


@torch.inference_mode()
def staged(paths, *, counts=(12,48), fuse_reference=True):
    """Audit the worker's actual split sizes, with every fallback identified.

    Stream a bounded number of decodes. Both the deployed and unmodified
    heads see the same inputs. Evaluate graph-equivalent fixed batches,
    plus partial batches on every detector profile.
    """
    from itertools import islice
    from . import deployment
    from .trt_runtime import ActivationPool, digest
    profile=deployment.open_profile()
    if profile is None:
        raise ValueError("No compatible staged detector profile")
    plans={name:Detector(name,"auto",native=profile.native,fuse_reference=fuse_reference)
           for name in MODELS if name!="ocr"}
    references={name:reference(name) for name in plans}
    pool=ActivationPool(profile.native,limit=117<<20)
    paths_by_head={}
    for model in plans.values():
        for h,w,*_ in SHAPES[model.name]:
            key=f"{model.name}-{w}x{h}"
            paths_by_head[key]=model._plan_path((h,w)) if (h,w) in model.approved else None
    pool.reserve([p for p in paths_by_head.values() if p is not None])
    for model in plans.values():
        model.pool=pool
    evidence=[]
    variations={8:[],9:[]}
    for path in paths:
        checksum=digest(path)
        for count in counts:
            it=examples(path,count)
            for offset in range(0,count,12):
                group=list(islice(it,12))
                if len(group)!=min(count-offset,12):
                    raise ValueError("Incomplete staged reference windows")
                metrics={}
                for name,model in plans.items():
                    guard()
                    for h,w,*_ in SHAPES[name]:
                        key=f"{name}-{w}x{h}"
                        x=make_batch(name,h,w,group)
                        y=torch.cat([references[name](b) for b in x.split(4)])
                        z=model(x)
                        if not torch.equal(z,model(x)):
                            raise ValueError("Nondeterministic output "+key)
                        if fuse_reference and paths_by_head[key] is None and not torch.equal(z,y):
                            raise ValueError("Reference arithmetic mismatch "+key)
                        metrics[key]=compare(name,y,z)
                        for size,panel in variations.items():
                            actual=torch.cat([model(b) for b in x.split(size)])
                            expected=torch.cat([references[name](piece)
                                                for b in x.split(size) for piece in b.split(4)])
                            if paths_by_head[key] is None and fuse_reference and not torch.equal(actual,expected):
                                raise ValueError("Partial batch reference mismatch "+key)
                            if len(panel)==len(evidence):
                                panel.append({})
                            panel[-1][key]=compare(name,expected,actual)
                evidence.append(dict(file=path.name,sha=checksum,count=count,offset=offset,
                                     frames=len(group),models=metrics))
                print(path.name,count,offset,len(group),sum(m["outliers"] for m in metrics.values()),
                      flush=True)
    return dict(package=deployment.SHA,fuse_reference=fuse_reference,
                approved={k:digest(v) if v is not None else None for k,v in paths_by_head.items()},
                variations={k:combine(v) for k,v in variations.items()},
                evidence=evidence,models=combine([e["models"] for e in evidence]))


def combine(reports):
    """Keep the worst deviation in either direction and add every outlier."""
    if not reports or not reports[0] or any(r.keys()!=reports[0].keys() for r in reports):
        raise ValueError("Incomplete detector panel")
    total={}
    for model in reports[0]:
        rows=[r[model] for r in reports]
        result={key:sum(row[key] for row in rows) for key in ("peaks","outliers")}
        for key in ("error_px","score","max_pixel_delta"):
            observed=[row[key] for row in rows if row[key] is not None]
            if not all(np.isfinite(v) and v>=0 for v in observed):
                raise ValueError("Invalid parity measurements")
            result[key]=max(observed,default=None)
        if result["peaks"] and (result["error_px"] is None or result["score"] is None):
            raise ValueError("Missing parity measurements")
        total[model]=result
    return total


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--video", action="append", type=Path, help="Repeat to verify multiple recordings")
    cli.add_argument("--certify", action="store_true", help="Replace local approval receipts after the full check")
    cli.add_argument("--staged", action="store_true",help="Verify all worker profiles including reference fallbacks")
    cli.add_argument("--output", type=Path)
    cli.add_argument("--count", type=int, default=12)
    args = cli.parse_args()
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    inputs=[ROOT/"fc27_cv_analytics/uploads"/f"twitch_2952248929_{part}.mp4"
            for part in ("1800_90s","4200_60s")]
    videos=args.video or inputs
    if args.staged:
        if args.certify or args.count!=12:
            cli.error("The staged check has fixed 12 and 48 window panels and never certifies raw plans")
        with torch.cuda.stream(torch.cuda.Stream()):
            report=staged(videos)
        if args.output:
            with args.output.open("x",encoding="utf-8") as file:
                json.dump(report,file,indent=2)
        if any(m["outliers"] or not m["peaks"] for panel in [report["models"],*report["variations"].values()]
               for m in panel.values()):
            raise SystemExit("Staged peak parity failed")
        raise SystemExit(0)
    if args.certify and (args.count<12 or not {p.resolve() for p in inputs}<={p.resolve() for p in videos}):
        cli.error("Approval requires both reference recordings and at least twelve windows per recording")
    evidence=[]
    with torch.cuda.stream(torch.cuda.Stream()):
        for path in videos:
            clock = clock_check(path)
            print(clock, flush=True)
            evidence.append(dict(clock=clock,models=parity(path, args.count)))
    models=combine([e["models"] for e in evidence])
    if args.certify:
        from .trt_runtime import certify
        for name in MODELS:
            if name != "ocr":
                certify(name,models,[e["clock"]["file"] for e in evidence])
    if args.output:
        args.output.write_text(json.dumps(dict(evidence=evidence,models=models),indent=2),encoding="utf-8")
    if any(v["outliers"] for v in models.values()):
        raise SystemExit("Peak parity failed")
