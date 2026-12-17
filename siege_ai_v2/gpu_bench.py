"""Local-only VPG benchmark. No live DB writes or network calls."""
import argparse
import sqlite3
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
import cv2
import psutil
import torch

from .baseline import LAB, ROOT, now, read, save
from .hls_streamer import is_fc27_running
from .stage2_detectors import DFinePlayerDetector
from .coverage import FrameStore
from .baseline import digest
import json

HALVES = sorted((ROOT/'ACG-DP video clips').glob('0[12]-*half.mp4'))


def guard():
    if is_fc27_running():
        raise InterruptedError('Paused for FC or unavailable process list')
    if torch.cuda.memory_reserved() > 9 * 1024**3:
        raise RuntimeError('9 GiB CUDA budget exceeded')


def sample():
    if len(HALVES) != 2:
        raise ValueError('Expected both local halves of fixture 1653934')
    frames = []
    for path in HALVES:
        cap = cv2.VideoCapture(str(path))
        try:
            for t in (16, 57, 136, 234, 286, 364):
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
                for _ in range(8):
                    ok, frame = cap.read()
                    if not ok:
                        raise ValueError(f'Cannot decode {path.name} at {t}')
                    frames.append(cv2.resize(frame, (1280,720), interpolation=cv2.INTER_AREA))
                    for _ in range(4):
                        cap.grab()
        finally:
            cap.release()
    return frames


def compare(reference, actual):
    """Same-class one-to-one box agreement within a three-pixel edge tolerance."""
    if len(reference) != len(actual):
        raise ValueError('frame mismatch')
    totals = []
    for k in (0, 1):
        hits = expected = seen = 0
        for a,b in zip(reference,actual):
            expected += len(a[k])
            seen += len(b[k])
            rest = list(b[k])
            for box in a[k]:
                distances = [max(abs(getattr(box,x)-getattr(other,x)) for x in ('x1','y1','x2','y2')) for other in rest]
                if distances and min(distances) <= 3:
                    hits += 1
                    rest.pop(distances.index(min(distances)))
        totals.append(dict(matched=hits,reference=expected,observed=seen))
    return dict(players=totals[0],balls=totals[1])


def detector_test(report):
    frames = sample()
    detector = DFinePlayerDetector()
    t = time.perf_counter()
    detector.load()
    detector.detect_batch(frames[:4])
    torch.cuda.synchronize()
    report.update(load_warm_s=time.perf_counter()-t,frames=len(frames),precision='fp16',batches=[])
    ref = None
    for size in (4,8,16,2):
        guard()
        torch.cuda.empty_cache()
        detector.detect_batch(frames[:size])
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        times = []
        for _ in range(3):
            guard()
            result = []
            start = time.perf_counter()
            for i in range(0,len(frames),size):
                result.extend(detector.detect_batch(frames[i:i+size]))
            torch.cuda.synchronize()
            times.append(time.perf_counter()-start)
        if ref is None:
            ref = result
        stats = dict(batch=size,times_s=times,fps=len(frames)/statistics.median(times),
                     reserved_mib=torch.cuda.max_memory_reserved()//2**20,**compare(ref,result))
        print(stats,flush=True)
        report['batches'].append(stats)
        save(LAB/'gpu-detector.json',report)


def decode_halves(frames):
    info = json.loads((LAB/'pilot.json').read_text(encoding='utf8'))
    if info['fixture']['match_id'] != 1653934 or len(HALVES) != 2:
        raise ValueError('Missing benchmark footage')
    boundaries = []
    for path, spec in zip(HALVES,info['files'],strict=True):
        if digest(path) != spec['sha256']:
            raise ValueError('Source mismatch')
        boundaries.append(len(frames))
        cap = cv2.VideoCapture(str(path))
        try:
            if cap.get(5) != 30:
                raise ValueError('Unexpected frame rate')
            for i in range(int(cap.get(7))):
                if i%600==0:
                    guard()
                if not cap.grab():
                    raise OSError('Truncated source')
                if i%5==0:
                    ok,f = cap.retrieve()
                    if not ok:
                        raise OSError('Bad frame')
                    frames.append(cv2.resize(f,(1280,720),interpolation=cv2.INTER_AREA))
        finally:
            cap.release()
    return dict(frames=frames,indices=range(len(frames)),eff_fps=6,period_starts=boundaries)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seconds',type=int,default=0)
    parser.add_argument('--match',action='store_true')
    parser.add_argument('--student',action='store_true',help='Isolated PlayerNet and camera-ball benchmark')
    parser.add_argument('--checked',action='store_true',help='Keep a separate replay after pass checks')
    parser.add_argument('--camera',action='store_true',help='Use a separate output for the integrated camera replay')
    args = parser.parse_args()
    if args.camera and not args.match:parser.error('--camera requires --match')
    if args.student and not args.camera:parser.error('--student requires --match --camera')
    if args.checked and not args.camera:parser.error('--checked requires --match --camera')
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0] < 9*1024**3:
        raise RuntimeError('Needs an idle CUDA GPU with 9 GiB free')
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    report = dict(utc=now(),gpu=torch.cuda.get_device_name(),torch=torch.__version__,
                  driver=subprocess.check_output(['nvidia-smi','--query-gpu=driver_version','--format=csv,noheader'],text=True).strip(),
                  shape=[1280,720],match_id=1653934)
    LAB.mkdir(exist_ok=True)
    if not args.seconds and not args.match:
        detector_test(report)
        return
    from .pipeline import run_v2_pipeline
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/'copy.sqlite'
        src = read()
        dst = sqlite3.connect(path)
        try:
            src.backup(dst)
            info = json.loads((LAB/'pilot.json').read_text(encoding='utf8'))
            dst.execute("DELETE FROM player_matches WHERE match_id=1653934")
            if args.match:
                dst.executemany("INSERT INTO player_matches(match_id,username,vpg_user_id,team_name,position) VALUES(1653934,?,?,?,?)",
                    [(p['name'],p['uid'],info['kit_order'][p['side']],p['role']) for p in info['roster']])
            dst.commit()
        finally:
            dst.close()
            src.close()
        start = time.perf_counter()
        def progress(stage,pct,msg):
            guard()
            print(round(time.perf_counter()-start,1),stage,pct,msg,flush=True)
        name = ('gpu-camera' if args.camera else 'gpu-match') if args.match else f'gpu-{args.seconds}-optimized'
        if args.student:name='gpu-student'
        if args.checked:name+='-checked'
        frames = FrameStore()
        try:
            stream = decode_halves(frames) if args.match else None
            report.update(decode_pair_s=time.perf_counter()-start, frames=len(frames))
            out = run_v2_pipeline('fixture-1653934' if stream else str(HALVES[0]),name, 'ACG PCS','DP ESPORT',
                 target_fps=6,max_seconds=args.seconds or None,runs_dir=LAB,db_path=path,match_id=1653934,
                 keep_frames=False,progress_cb=progress,pre_streamed=stream,score_str='2-1' if stream else '',
                 throttle='balanced' if stream else 'full',benchmark_student=args.student)
        finally:
            frames.close()
        report.update(wall_s=time.perf_counter()-start,reserved_mib=torch.cuda.max_memory_reserved()//2**20,
                      allocated_mib=torch.cuda.max_memory_allocated()//2**20,bench=out['v2_benchmarks'],
                      duration_s=out['duration_s'],fps=out['fps'],verified=out['coverage']['verified'])
        save(LAB/f"{name}.json",report)
        print(report)


if __name__ == '__main__':
    main()
