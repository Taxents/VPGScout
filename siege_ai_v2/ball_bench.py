"""Paired camera benchmark through the same resolution and frame codec as the worker."""
import math,time
import cv2,numpy as np,torch
from .baseline import LAB,digest,save
from .gpu_bench import guard
from .ball_data import frames,read
from .camera_ball import load,candidates,WEIGHTS

V2=WEIGHTS.with_name('camera-ball-v2.pt')


def stored(frame):
    scaled=cv2.resize(frame,(1280,720),interpolation=cv2.INTER_AREA)
    return cv2.imdecode(cv2.imencode('.jpg',scaled,[cv2.IMWRITE_JPEG_QUALITY,93])[1],1)


def benchmark():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<4*1024**3:
        raise RuntimeError('GPU busy')
    checks=read('ball-checks.json')
    spec=read('pilot.json')
    if checks['files']!=[s['sha256'] for s in spec['files']] or checks['fps']!=6:
        raise ValueError('Camera benchmark mismatch')
    start=time.perf_counter()
    net=load(path=V2)
    baseline=load()
    repeat,score,output=[],[],[]
    predict_s=0
    for period,points in enumerate(checks['points'],1):
        inputs=[stored(frame) for i,frame in frames(period,[s[0] for s in points])]
        predictions=sum([candidates(baseline,inputs[j:j+6]) for j in range(0,len(inputs),6)],[])
        repeat.append(sum(bool(p) and math.dist(t[1:],p[0][:2])<=4 for t,p in zip(points,predictions)))
        rows=[]
        batch=[]
        n=spec['files'][period-1]['frames']//5
        for i,fr in frames(period,range(n)):
            if i%120==0:guard()
            batch.append(stored(fr))
            if len(batch)==8 or i+1==n:
                t=time.perf_counter()
                rows.extend(candidates(net,batch))
                predict_s+=time.perf_counter()-t
                batch.clear()
            if i%600==0:print(period,i,round(time.perf_counter()-start,1),flush=True)
        score.append(sum(bool(rows[i]) and math.dist([x,y],rows[i][0][:2])<=4 for i,x,y in points))
        output.append(rows)
    report=dict(match_id=checks['mid'],fps=6,files=checks['files'],model=digest(V2),
        device=torch.cuda.get_device_name(),frames=sum(map(len,output)),reviewed=list(map(len,checks['points'])),
        baseline_within_4px=repeat,within_4px=score,wall_s=time.perf_counter()-start,predict_s=predict_s,
        reserved_mib=torch.cuda.max_memory_reserved()//(1024**2))
    print(report)
    save(LAB/'ball-detections.json',dict(report=report,periods=output))
    save(LAB/'ball-bench.json',report)


if __name__=='__main__':benchmark()
