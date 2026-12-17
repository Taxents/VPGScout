"""Compare uncached, interrupted and resumed D-FINE + local ball inference on both halves."""
from contextlib import closing
from pathlib import Path
import tempfile,sqlite3,time
import cv2
import torch
from .gpu_bench import guard,HALVES,FrameStore,DFinePlayerDetector
from .baseline import LAB,save,digest
from .ball_data import read
from .camera_stream import CameraStream
from .camera_resume import signature,detect,Chunks
from .batching import CameraInference
from .queue_lease import Lease
from .auto_queue import ensure_auto_queue_schema


def clip(store):
    spec=read('pilot.json')
    if spec['fixture']['match_id']!=1653934 or len(HALVES)!=2:raise ValueError('Missing source')
    for path,info in zip(HALVES,spec['files'],strict=True):
        if digest(path)!=info['sha256']:raise ValueError('Different source')
        cap=cv2.VideoCapture(str(path))
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC,120000)
            for _ in range(150):
                ok,img=cap.read()
                if not ok:raise ValueError('Truncated source')
                store.append(cv2.resize(img,(1280,720),interpolation=cv2.INTER_AREA))
                for _ in range(4):cap.grab()
        finally:cap.release()


def check():
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(4)
    if not torch.cuda.is_available():raise RuntimeError('No CUDA device')
    with tempfile.TemporaryDirectory() as tmp,closing(FrameStore()) as frames:
        clip(frames)
        db=Path(tmp)/'copy.sqlite'
        with closing(sqlite3.connect(db)) as c:
            ensure_auto_queue_schema(c)
            c.execute("INSERT INTO vod_processing_queue(match_id,home_team,away_team) VALUES(1653934,'ACG','DP')")
            c.commit()
            def claim():
                job=Lease(1653934,tmp)
                with c:
                    c.execute('BEGIN IMMEDIATE')
                    job.claim(c)
                return job
            job=claim()
            detector=DFinePlayerDetector()
            key,ball=signature(detector,4,6,120,'local halves',[0,150])
            infer=CameraInference(detector,4)
            live=[i%17!=0 for i in range(len(frames))]
            infer.detect(frames[:4])
            def run(cache=None,interrupt=False):
                def progress(i):
                    guard()
                    if interrupt and i>=140:raise InterruptedError('Injected stop')
                frames.cache.clear()
                camera=CameraStream('cuda')
                start=time.perf_counter()
                p,b=detect(frames,live,4,infer,camera,0,progress,cache)
                if camera.error:raise RuntimeError(camera.error)
                return (p,b,camera.rows,camera.icons),time.perf_counter()-start
            reference,base=run()
            chunks=Chunks(db,job,frames,live,key,ball)
            try:run(chunks,True)
            except InterruptedError:pass
            else:raise ValueError('Did not interrupt')
            if chunks.metrics['saved']!=120:raise ValueError('Bad checkpoint')
            job.update(c,status='QUEUED')
            job=claim()
            retry=Chunks(db,job,frames,live,key,ball)
            result,cold=run(retry)
            if result!=reference or retry.metrics['restored']!=120:raise ValueError('Retry mismatch')
            detector.unload()
            repeat=Chunks(db,job,frames,live,key,ball)
            result,warm=run(repeat)
            if result!=reference or repeat.metrics['restored']!=300 or detector.model is not None:
                raise ValueError('Cache replay mismatch')
            output=dict(match_id=1653934,samples=300,live=sum(live),batch=4,exact=True,
                reference_s=base,retry_s=cold,reuse_s=warm,first=chunks.metrics,retry=retry.metrics,
                replay=repeat.metrics,player_boxes=sum(map(len,result[0])),device=torch.cuda.get_device_name())
            print(output)
            save(LAB/'camera-resume.json',output)


if __name__=='__main__':check()

