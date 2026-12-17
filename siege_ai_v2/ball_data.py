"""Local camera-ball annotation helpers. Store coordinates and source hashes only."""
import json
from pathlib import Path
import cv2,numpy as np
from .baseline import LAB,ROOT,digest,save
from .review_store import Store


def read(name):
    return json.loads((LAB/name).read_text(encoding='utf-8-sig'))


def source(period):
    f=read('pilot.json')['files'][period-1]
    path=ROOT/f['path']
    if digest(path)!=f['sha256']:raise ValueError('Replay source changed')
    return path


def frames(period,indices):
    """Six Hz timebase, native 30 fps decoder. Never persist full frames."""
    cap=cv2.VideoCapture(str(source(period)),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,2])
    try:
        if cap.get(5)!=30:raise ValueError('Unexpected FPS')
        frame=0
        for i in indices:
            if frame>i*5:raise ValueError('Indices out of order')
            if i*5-frame>120:
                if not cap.set(1,i*5):raise ValueError('Seek error')
                frame=i*5
            while frame<i*5:
                if not cap.grab():raise ValueError('Truncated input')
                frame+=1
            ok,bgr=cap.read()
            if not ok or bgr.shape!=(540,960,3):raise ValueError('Invalid frame')
            frame+=1
            yield i,bgr
    finally:
        cap.release()


def training_pool():
    exclusions=[e['corrected_s'] for e in read('pilot-labels.json')['edits'] if e['id'].startswith('M1')]
    rows=Store().observations(read('review.json')['run'])
    points={round(r['s']*6):r['markers'][0][:2] for r in rows if r['period']==1 and
            len(r.get('markers',[]))==1 and min(abs(r['s']-s) for s in exclusions)>10}
    patches=[]
    for i,fr in frames(1,sorted(points)):
        px,py=points[i]
        if px<47 or px>=913 or py<60 or py>476:continue
        region=fr[py-34:py+34,px-46:px+46]
        gray=cv2.cvtColor(region,cv2.COLOR_BGR2GRAY).astype(np.float32)
        # Annotator proposals only. Compare bright peak, dark base and green surround.
        avg=cv2.blur(gray,(3,3))
        base=np.roll(avg,-3,axis=0)
        delta=avg-base
        bg=cv2.blur(gray,(11,11))
        ring=cv2.blur((gray-bg)**2,(13,13))**.5
        outer=(cv2.blur((gray-bg)**2,(15,15))*225-cv2.blur((gray-bg)**2,(9,9))*81)/144
        around=np.sqrt(np.maximum(outer,0))
        # Triangles are brighter along their top edge than the lower half.
        score=.75*(avg-bg)+.7*delta-.45*ring-2*around
        score-=np.maximum(0,(np.roll(avg,2,axis=0)-np.roll(avg,-1,axis=0)))*.65
        score-=np.maximum(0,avg-205)*1.5
        score[:9]=score[-10:]=score[:,:9]=score[:,-9:]=0
        _,v,_,(x,y)=cv2.minMaxLoc(score)
        u,w=px+x-46,py+y-33
        if v>=33:
            patches.append((round(v,1),i,u,w,fr[w-12:w+13,u-12:u+13].copy()))
    patches.sort(key=lambda t:-t[0])
    save(LAB/'ball-proposals.json',[row[:4] for row in patches])
    return patches


def sheet(patches,start,cols=16,n=160):
    tiles=[]
    for k in range(start,start+n):
        t=np.zeros((69,64,3),np.uint8)
        if k<len(patches):
            t[:54,5:59]=cv2.resize(patches[k][-1],(54,54),interpolation=cv2.INTER_NEAREST)
            cv2.putText(t,str(k),(15,66),0,.41,(210,210,210),1,cv2.LINE_AA)
        tiles.append(t)
    return np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0,n,cols)])


if __name__=='__main__':
    cv2.setNumThreads(1)
    pool=training_pool()
    print(len(pool),pool[0][:4],pool[-1][:4])
    for k in range(0,len(pool),160):
        cv2.imwrite(str(LAB/f'annotation-{k}.png'),sheet(pool,k))
