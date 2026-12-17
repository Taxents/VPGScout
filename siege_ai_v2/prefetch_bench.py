"""Interleaved warm replay to isolate the effect of overlapping JPEG decode."""
from contextlib import closing
import time,statistics
import cv2
import torch
from .gpu_bench import guard,sample,DFinePlayerDetector,FrameStore,compare
from .baseline import LAB,save
from .batching import camera_batches,CameraInference


def main():
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<9*1024**3:
        raise RuntimeError('Needs an idle CUDA GPU')
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    detector=DFinePlayerDetector()
    with closing(FrameStore()) as frames:
        for f in sample():
            frames.append(f)
        summary=[]
        for size in (4,8):
            infer=CameraInference(detector,size)
            infer.detect(frames[:size])
            ref=None
            timings={False:[],True:[]}
            for enabled in (False,True,True,False,False,True):
                guard()
                frames.cache.clear()
                result=[]
                torch.cuda.synchronize()
                start=time.perf_counter()
                for _,batch in camera_batches(frames,[True]*len(frames),size,enabled):
                    result.extend(infer.detect(batch))
                torch.cuda.synchronize()
                timings[enabled].append(time.perf_counter()-start)
                if ref is None:
                    ref=result
                if result!=ref:
                    raise ValueError(f'Changed result {compare(ref,result)}')
            record=dict(batch=size,frames=len(frames),timings=timings,
                        sequential=statistics.median(timings[False]),prefetch=statistics.median(timings[True]),
                        exact=True)
            print(record,flush=True)
            summary.append(record)
            save(LAB/'prefetch-bench.json',summary)


if __name__=='__main__':
    main()
