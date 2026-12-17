"""Benchmark the camera-only path using the development replay, isolated from Studio."""
import time,cv2,torch
from .baseline import LAB,save
from .coverage import FrameStore,inspect_broadcast
from .gpu_bench import guard,decode_halves
from .ball_data import read,frames
from .observations import controller_icons
from .ball_bench import stored
from .batching import camera_batches,CameraInference
from .stage2_detectors import DFinePlayerDetector
from .stage3_tracker import DinoV2ReIDExtractor


def collect():
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<5*1024**3:
        raise RuntimeError('GPU busy')
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    start=time.monotonic()
    f=FrameStore()
    try:
        stream=decode_halves(f)
        ing,cov=inspect_broadcast(f,6,'fixture-1653934','ACG PCS','DP ESPORT',('ACG','DP'),lambda *a:guard())
        files=[p['sha256'] for p in read('pilot.json')['files']]
        save(LAB/'ball-coverage.json',dict(coverage=cov,live=ing.live_frame_mask,cuts=ing.cut_frames,
            periods=stream['period_starts'],files=files,elapsed=time.monotonic()-start))
        print('live',cov['live_seconds'],flush=True)
        detector=DFinePlayerDetector()
        inference=CameraInference(detector,8)
        out=[]
        for indices,batch in camera_batches(f,ing.live_frame_mask,8,True):
            if indices.start%120==0:guard()
            if indices.start%600==0:print(indices.start,round(time.monotonic()-start,1),flush=True)
            result=iter(zip(batch,inference.detect(batch),strict=True))
            for i in indices:
                if not ing.live_frame_mask[i]:
                    out.append([])
                    continue
                frame,(boxes,_)=next(result)
                row=[]
                for b in boxes:
                    patch=frame[max(0,int(b.y1)):int(b.y2),max(0,int(b.x1)):int(b.x2)]
                    lab=DinoV2ReIDExtractor._kit_lab6(patch)
                    row.append([round(b.foot_px[0]*.75),round(b.foot_px[1]*.75),round((b.y2-b.y1)*.75),
                                round(b.conf,3),*[int(v) for v in lab]])
                out.append(row)
        save(LAB/'camera-players.json',dict(files=files,rows=out,seconds=time.monotonic()-start))
        print(len(out),sum(map(len,out)),round(time.monotonic()-start,1))
    finally:
        f.close()

def icons():
    cv2.setNumThreads(1)
    spec=read('pilot.json')
    badges=[]
    for period,detail in enumerate(spec['files'],1):
        for i,fr in frames(period,range(detail['frames']//5)):
            if i%300==0:guard()
            badges.append(controller_icons(cv2.resize(stored(fr),(960,540),interpolation=cv2.INTER_AREA)))
    save(LAB/'camera-icons.json',dict(files=[p['sha256'] for p in spec['files']],rows=badges))
    print(len(badges),sum(map(len,badges)))


if __name__=='__main__':
    import sys
    if '--icons' in sys.argv:icons()
    else:collect()
