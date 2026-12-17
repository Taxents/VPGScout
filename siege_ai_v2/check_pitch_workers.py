"""Measure ordered preparation with the same camera frames and pitch geometry."""
from time import perf_counter
from statistics import median
import cv2,numpy as np
from .gpu_bench import sample
from .baseline import LAB,save
from .coverage import FrameStore
from .stage1_calibration import prepared_frames,BroadTrackPitchCalibrator


def trial(store,workers):
    store.cache.clear()
    cal=BroadTrackPitchCalibrator(1280,720)
    live=[i%17!=0 for i in range(len(store))]
    start=perf_counter()
    result=[]
    for i,features in prepared_frames(store,range(len(store)),live,workers):
        if not i or live[i]:
            c=cal.calibrate_frame(i,store[i],[],[],(i%90,34),is_cut=i%8==0,features=features)
            result.append(c.H_img_to_world)
    return perf_counter()-start,np.stack(result)


if __name__=='__main__':
    cv2.setNumThreads(2)
    store=FrameStore()
    try:
        for frame in sample():store.append(frame)
        times={k:[] for k in (1,2,3)}
        _,reference=trial(store,1)
        for k in (1,2,3,3,2,1,2,1,3):
            elapsed,current=trial(store,k)
            np.testing.assert_array_equal(reference,current)
            times[k].append(elapsed)
        summary=dict(samples=len(store),frames=len(reference),exact=True,median_s={k:round(median(v),4) for k,v in times.items()})
        print(summary)
        save(LAB/'pitch-workers.json',summary)
    finally:store.close()

