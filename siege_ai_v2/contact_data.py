"""Generate review panels in memory and map crop-local labels to native pixels."""
import base64
import cv2,numpy as np
from .ball_data import frames,read
from .baseline import LAB,save
from .review_store import Store


def pool():
    refs=[e['corrected_s'] for e in read('pilot-labels.json')['edits'] if e['id'].startswith('M1')]
    known={i for i,*_ in read('ball-centres.json')['points']}
    opts=[]
    ball=read('gpu-auto-kit/camera-control.json')['ball']
    for r in Store().observations(read('review.json')['run']):
        if r['period']!=1 or not r.get('live') or len(r.get('markers',[]))!=1:continue
        i=round(r['s']*6)
        if i in known or min(abs(i/6-t) for t in refs)<=10:continue
        x,y=r['markers'][0][:2]
        if x<35 or x>924 or y<60 or y>482:continue
        opts.append((i,x,y))
    rng=np.random.default_rng(108)
    rng.shuffle(opts)
    opts.sort(key=lambda t:bool(ball[t[0]]))
    return opts


def test_pool():
    """Reserve randomly spaced second-half samples before viewing predictions."""
    refs=[e['corrected_s'] for e in read('pilot-labels.json')['edits'] if e['id'].startswith('M2')]
    options=[]
    for r in Store().observations(read('review.json')['run']):
        if r['period']!=2 or not r.get('live') or len(r.get('markers',[]))!=1:continue
        x,y=r['markers'][0][:2]
        if x<35 or x>924 or y<60 or y>482 or min(abs(r['s']-s) for s in refs)<=10:continue
        options.append((round(r['s']*6),x,y))
    np.random.default_rng(411).shuffle(options)
    samples=[]
    for item in options:
        if all(abs(t-item[0])>=4 for t,*_ in samples):samples.append(item)
    return samples


def panel(start,n=72,test=False):
    opts=(test_pool() if test else pool())[start:start+n]
    rect={i:(x,y) for i,x,y in opts}
    tiles={}
    for i,fr in frames(2 if test else 1,sorted(rect)):
        x,y=rect[i]
        # 60 by 40 native pixels at 2x scale. Printed index and 10 px ticks.
        t=np.zeros((100,140,3),np.uint8)
        t[:80,:120]=cv2.resize(fr[y-20:y+20,x-30:x+30],(120,80),interpolation=cv2.INTER_NEAREST)
        t[80:85,:120:10]=255;t[::10,120:126]=255
        tiles[i]=t
    out=[]
    for j,(i,x,y) in enumerate(opts,start):
        cv2.putText(tiles[i],str(j),(6,98),0,.46,(220,220,220),1,cv2.LINE_AA)
        out.append(tiles[i])
    print(base64.b64encode(cv2.imencode('.jpg',np.vstack([np.hstack(out[j:j+8]) for j in range(0,n,8)]),[cv2.IMWRITE_JPEG_QUALITY,97])[1]).decode())


def labels(notes,test=False):
    opts=test_pool() if test else pool()
    mapped={}
    for label in notes.split():
        j,x,y=map(int,label.split(','))
        i,u,v=opts[j]
        if not (0<=x<120 and 0<=y<80) or i in mapped:raise ValueError(label)
        mapped[i]=[u-30+round(x/2),v-20+round(y/2)]
    period=2 if test else 1
    save(LAB/('contact-checks.json' if test else 'contact-centres.json'),dict(
        sha256=read('pilot.json')['files'][period-1]['sha256'],period=period,
        points=[[i,*mapped[i]] for i in sorted(mapped)]))
    print(len(mapped))


if __name__=='__main__':
    import sys
    panel(int(sys.argv[1]),test='--test' in sys.argv)

