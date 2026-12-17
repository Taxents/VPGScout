"""Independent numeric peak extraction and empty-field control."""
from .train_seven import model,OUTPUT,guard,resolve_twitch_hls_url,crops,LAB,VOD,digest
import numpy as np,torch,cv2,time
from .seven_radar import infer


def read(net,vod,start,duration,left,name):
    guard()
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    t=time.perf_counter()
    batch=[]
    rows=[]
    for im in crops(url,start,duration,hz=6,left=left):
        if not batch:batch.extend([im]*3)
        batch.append(im)
        if len(batch)==102:
            guard()
            rows.extend(infer(net,batch))
            del batch[:-6]
    rows.extend(infer(net,batch+[batch[-1]]*3))
    assert len(rows)==duration*6
    np.savez_compressed(LAB/('seven-'+name+'.npz'),points=np.concatenate(rows),
        offsets=np.cumsum([0]+list(map(len,rows))),vod=vod,start=start,left=left,model=digest(OUTPUT))
    print(name,len(rows),round(time.perf_counter()-t,2),torch.cuda.max_memory_reserved()//2**20,flush=True)


if __name__=='__main__':
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    net=model()
    net.load_state_dict(torch.load(OUTPUT,weights_only=True,map_location='cpu'))
    read(net,VOD,1480,1014,528,'noir')
    read(net,VOD,2016,90,276,'empty')
    read(net,'2952239231',4967,1060,528,'mindset')

