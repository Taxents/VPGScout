"""Compare D-FINE results and elapsed time with CPU mask preparation overlapped."""
from time import perf_counter
from statistics import median
import cv2,torch
from .gpu_bench import guard,sample,DFinePlayerDetector
from .baseline import LAB,save


def trial(detector,frames,n):
    detector.mask_workers=n
    guard()
    torch.cuda.synchronize()
    start=perf_counter()
    result=[]
    for i in range(0,len(frames),4):
        if i%48==0:guard()
        result.extend(detector.detect_batch(frames[i:i+4]))
    torch.cuda.synchronize()
    return result,perf_counter()-start


if __name__=='__main__':
    guard()
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    frames=sample()
    detector=DFinePlayerDetector()
    try:
        assert detector.device=='cuda'
        trial(detector,frames[:8],0)
        data={0:[],2:[]}
        ref=None
        for n in (0,2,2,0):
            boxes,elapsed=trial(detector,frames,n)
            if ref is None:ref=boxes
            assert boxes==ref
            data[n].append(elapsed)
            print(n,elapsed,flush=True)
        summary=dict(samples=len(frames),players=sum(len(x) for x,y in ref),balls=sum(len(y) for x,y in ref),
                     exact=True,median_s={k:round(median(v),4) for k,v in data.items()})
        print(summary)
        save(LAB/'overlap.json',summary)
    finally:detector.unload()

