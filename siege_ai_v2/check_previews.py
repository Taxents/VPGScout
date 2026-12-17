"""Compare old two-pass and fused preview bytes using short local VPG source samples."""
from pathlib import Path
from statistics import median
from hashlib import sha256
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time
import cv2
from .baseline import LAB,save
from .decode_bench import HALVES
from .coverage import FrameStore
from .preview_frames import frames_for_review


def sample(path,store):
    video=cv2.VideoCapture(str(path),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,2])
    try:
        if not video.isOpened():raise OSError('Cannot open half')
        video.set(cv2.CAP_PROP_POS_MSEC,95000)
        fps=video.get(cv2.CAP_PROP_FPS)
        assert fps>=6
        i=0
        while len(store)<48:
            assert video.grab()
            if i==round(len(store)*fps/6):
                ok,bgr=video.retrieve()
                assert ok
                store.append(cv2.resize(bgr,(1280,720),interpolation=cv2.INTER_AREA))
            i+=1
    finally:
        video.release()


def trial(store,world,folder,fused):
    store.cache.clear()
    check=sha256()
    start=time.perf_counter()
    if fused:
        for i,wf,frame,meta in frames_for_review(store,world,folder,lambda i:None):
            assert meta==(f'f_{i:04d}.jpg',1280,720)
            if wf.is_live:check.update(frame[0])
    else:
        for i,wf in enumerate(world):
            if wf.is_live:check.update(store[i][0])
        for i in range(len(store)):
            img=cv2.resize(store[i],(640,360),interpolation=cv2.INTER_AREA)
            assert cv2.imwrite(str(folder/f'f_{i:04d}.jpg'),img,[cv2.IMWRITE_JPEG_QUALITY,80])
    elapsed=time.perf_counter()-start
    size=0
    for i in range(len(store)):
        payload=(folder/f'f_{i:04d}.jpg').read_bytes()
        size+=len(payload)
        check.update(payload)
    return elapsed,check.hexdigest(),size


def run():
    assert len(HALVES)==2
    cv2.setNumThreads(1)
    results=[]
    for path in HALVES:
        store=FrameStore()
        try:
            sample(path,store)
            world=[SimpleNamespace(is_live=i%10!=0) for i in range(len(store))]
            with TemporaryDirectory() as temp:
                root=Path(temp)
                times={False:[],True:[]}
                hashes=set()
                for turn in range(4):
                    for fused in (turn%2==1,turn%2==0):
                        folder=root/str(turn)/str(fused)
                        folder.mkdir(parents=True)
                        elapsed,checksum,size=trial(store,world,folder,fused)
                        hashes.add(checksum)
                        times[fused].append(elapsed)
                assert len(hashes)==1
            assert not root.exists()
            results.append(dict(source=path.name,start=95,frames=len(store),checksum=checksum,bytes=size,
                        old_s=round(median(times[False]),4),fused_s=round(median(times[True]),4),cleaned=True))
        finally:
            store.close()
    print(results)
    save(LAB/'preview-comparison.json',dict(fixture=1653934,results=results,mask='every tenth frame marked non-live for export testing'))


if __name__=='__main__':run()
