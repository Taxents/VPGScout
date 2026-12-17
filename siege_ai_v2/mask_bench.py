"""Paired CPU microbenchmark on both local VPG halves. Compare every output byte."""
import statistics
import time
import cv2
import numpy as np
from .baseline import LAB,save
from .gpu_bench import sample
from .stage1_calibration import turf_pixels
from .test_acceleration import new_masks,old_masks


def main():
    cv2.setNumThreads(2)
    frames=sample()
    times={'numpy':[],'opencv':[]}
    count=0
    for start in range(0,len(frames),8):
        batch=frames[start:start+8]
        gray=[cv2.cvtColor(a,cv2.COLOR_BGR2GRAY) for a in batch]
        for i in range(1,len(batch)-1):
            hsv=cv2.cvtColor(batch[i],cv2.COLOR_BGR2HSV)
            hat=cv2.morphologyEx(gray[i],cv2.MORPH_TOPHAT,cv2.getStructuringElement(cv2.MORPH_RECT,(11,11)))
            args=(hsv,hat,turf_pixels(hsv),
                  cv2.absdiff(gray[i-1],gray[i]),cv2.absdiff(gray[i],gray[i+1]))
            data={}
            for name,fn in [('numpy',old_masks),('opencv',new_masks)][::1 if i%2 else -1]:
                t=time.perf_counter()
                data[name]=fn(*args)
                times[name].append((time.perf_counter()-t)*1000)
            for a,b in zip(*data.values()):
                if not np.array_equal(a,b):
                    raise AssertionError('mask mismatch')
            count+=1
    medians={k:round(statistics.median(v),3) for k,v in times.items()}
    result=dict(triplets=count,mask_sets_equal=count,ms_per_set=medians,opencv_threads=2)
    save(LAB/'mask-bench.json',result)
    print(result)


if __name__=='__main__':
    main()
