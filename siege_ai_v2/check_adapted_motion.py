"""Paired comparison using identical 12 Hz timestamps and crops for both models."""
from .adapt_temporal import ADAPTED,WEIGHTS,crops,guard,resolve_twitch_hls_url
from .check_temporal import measure,TemporalRadar,digest,torch,np,LAB,save,compare
import time


def run():
    guard()
    torch.set_num_threads(2)
    url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
    models={}
    results={}
    for path in (WEIGHTS,ADAPTED):
        m=TemporalRadar()
        m.load_state_dict(torch.load(path,map_location='cpu',weights_only=True))
        models[path]=m.to('cuda',memory_format=torch.channels_last).eval()
        results[path]=[]
    start=time.monotonic()
    batch=[]
    def flush():
        for path,net in models.items():
            results[path].extend(measure(net,batch))
        del batch[:-2]
    for i,im in enumerate(crops(url,4970,900)):
        if not i:batch.append(im)
        if i%1800==0:print(i,len(results[ADAPTED]),flush=True)
        batch.append(im)
        if len(batch)==26:flush()
    batch.append(batch[-1])
    flush()
    checks={}
    for path,rows in results.items():
        assert len(rows)==10800
        np.savez_compressed(LAB/(path.stem+'-12.npz'),points=np.concatenate(rows),
            offsets=np.cumsum([0]+[len(r) for r in rows]),model=digest(path),vod='2954983023',start=4970,hz=12)
        checks[path.stem]=compare({12:rows})[12]
    save(LAB/'motion-paired-check.json',dict(source='2954983023',start=4970,seconds=time.monotonic()-start,checks=checks))


if __name__=='__main__':run()
