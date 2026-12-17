"""Read the public 1658021 radar at the worker's normal timestamps, retaining numbers only."""
import numpy as np
from .baseline import LAB
from .check_paired_radar import fixture
from .classic_radar import load
from .adapt_temporal import crops,resolve_twitch_hls_url,guard
from .colour_peaks import extract


def capture():
    import torch,time
    guard()
    data,_=fixture()
    url,_=resolve_twitch_hls_url(data['vod'],prefer_height=720)
    model=load('cuda')
    start=time.monotonic()
    blocks=[]
    batch=[]
    with torch.inference_mode():
        for img in crops(url,4970,900,hz=6):
            batch.append(img)
            if len(batch)==24:
                x=torch.from_numpy(np.stack(batch)).cuda().float().permute(0,3,1,2)
                scores=model((x-90)/64).softmax(1)
                blocks.append(extract(scores))
                batch.clear()
                if len(blocks)%50==0:print('Samples',len(blocks)*24,flush=True)
    values=np.concatenate(blocks)
    assert values.shape==(5400,11,6,7)
    hits=total=0
    for i,f in enumerate(data['tracking']['frames']):
        for k,x,y,seg,q in f['team']:
            if q<.85:continue
            total+=1
            hits+=int(any(abs(int(u)-x)<=1 and abs(int(v)-y)<=1 and p>120 for u,v,p,*_ in values[i,k-4]))
    print('Strong matches',hits,total,time.monotonic()-start,flush=True)
    assert hits>.9*total
    np.savez_compressed(LAB/'colour-peaks.npz',values=values,track_key=data['track_key'],vod=data['vod'],start=4970)


if __name__=='__main__':capture()

