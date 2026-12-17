"""Check sample alignment before comparing anonymous shirt clusters to HUD positions."""
import time,json
import numpy as np
import cv2,torch
from .baseline import LAB,digest,save
from .adapt_temporal import crops,guard,resolve_twitch_hls_url
from .fast_players import detect,load,MODEL
from .stage3_tracker import DinoV2ReIDExtractor,UnsupervisedKitClassifier
from .hud_geometry import landmarks,strip


def run():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    d=json.loads((LAB/'anonymous-1656073'/'camera-control.json').read_text())
    src=LAB/'registered-fade-stream.npz'
    with np.load(src) as z:
        assert str(z['vod'])=='2955082351' and int(z['start'])==42 and int(z['hz'])==6
        signatures=z['evidence']
    assert len(signatures)==len(d['live'])==6320
    url,_=resolve_twitch_hls_url('2955082351',prefer_height=720)
    net=load()
    kit=UnsupervisedKitClassifier()
    rows=[[] for _ in signatures]
    batch=[]
    indices=[]
    samples=[]
    start=time.monotonic()
    def flush():
        for i,im,people in zip(indices,batch,detect(net,batch),strict=True):
            for x,y,h,q in people:
                r=max(4,round(h*.26))
                patch=im[max(0,y-h):y,max(0,x-r):x+r]
                lab=DinoV2ReIDExtractor._kit_lab6(patch).astype(np.float32)
                kit.observe(lab,x)
                rows[i].append([x,y,h,q,lab])
        indices.clear()
        batch.clear()
    for i,im in enumerate(crops(url,42,1054,hz=6,full=True)):
        samples.append(landmarks(strip(im)))
        if d['live'][i]:
            batch.append(cv2.resize(im,(960,540),interpolation=cv2.INTER_AREA))
            indices.append(i)
            if len(batch)==8:flush()
        if i%900==0:print(i,time.monotonic()-start,flush=True)
        if i+1==len(rows):break
    flush()
    cv2.setRNGSeed(1973)
    kit.fit()
    for row in rows:
        for p in row:
            side,confidence=kit.predict(p.pop())
            p.extend([{'HOME':0,'AWAY':1}.get(side,-1),round(float(confidence),3)])
    exact=int(np.all(np.array(samples)==signatures,axis=1).sum())
    print('Exact signatures',exact,'bodies',sum(map(len,rows)),flush=True)
    save(LAB/'anonymous-feet.json',dict(rows=rows,source=digest(src),weights=digest(MODEL),
        exact=exact,signatures=samples,seconds=time.monotonic()-start))


if __name__=='__main__':run()
