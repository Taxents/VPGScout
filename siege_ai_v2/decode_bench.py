"""Paired FFmpeg decodes from both real VPG halves. Compare every output pixel by digest."""
from hashlib import sha256
from pathlib import Path
import statistics
import subprocess
import time
from .baseline import LAB,ROOT,now,save,digest
from .hls_streamer import find_ffmpeg_exe,is_fc27_running

HALVES=sorted((ROOT/'ACG-DP video clips').glob('0[12]-*half.mp4'))


def run(path,accel,seconds=40):
    if is_fc27_running():
        raise InterruptedError('Game running')
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-ss','95','-t',str(seconds)]
    if accel=='nvdec':
        cmd+=['-hwaccel','cuda','-hwaccel_output_format','cuda']
    elif accel=='cpu4':
        cmd+=['-threads','4']
    download=',hwdownload,format=nv12,format=yuv420p' if accel=='nvdec' else ''
    cmd+=['-i',str(path),'-an','-vf',f'fps=6{download},scale=1280:720','-f','rawvideo','-pix_fmt','bgr24','pipe:1']
    check=sha256()
    n=0
    start=time.perf_counter()
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as p:
        try:
            while True:
                buf=p.stdout.read(1280*720*3)
                if not buf:break
                if len(buf)!=1280*720*3:raise ValueError('Partial frame')
                check.update(buf)
                n+=1
                if n%60==0 and is_fc27_running():raise InterruptedError('Game running')
            if p.wait(timeout=10):raise RuntimeError(p.stderr.read(350).decode(errors='replace'))
        finally:
            if p.poll() is None:p.kill()
    if n!=seconds*6:raise ValueError(f'Unexpected frame count {n}')
    return dict(method=accel,seconds=round(time.perf_counter()-start,3),frames=n,sha256=check.hexdigest())


if __name__=='__main__':
    if len(HALVES)!=2:raise ValueError('Missing VPG halves')
    methods=['default','cpu4','nvdec']
    rows=[]
    for i,half in enumerate(HALVES):
        h=digest(half)
        for turn in range(2):
            for method in (methods if (i+turn)%2==0 else methods[::-1]):
                result=run(half,method)
                print(half.name,method,result['seconds'],result['sha256'][:10],flush=True)
                rows.append(dict(file=half.name,source=h,**result))
    summary={m:statistics.median(r['seconds'] for r in rows if r['method']==m) for m in methods}
    exact=all(len({r['sha256'] for r in rows if r['file']==half.name})==1 for half in HALVES)
    save(LAB/'decode-paired.json',dict(utc=now(),fixture=1653934,median=summary,identical=exact,results=rows))
    print(summary,exact)
