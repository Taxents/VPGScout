"""Measure single-source temporal HUD coverage across both halves of a VPG fixture."""
import time,torch,numpy as np
from pathlib import Path
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .baseline import LAB,digest
from .pair_shapes import infer
from .classic_radar import Scanner


def run(vod='2953157619',offset=1480,seconds=1014):
    guard()
    torch.set_num_threads(2)
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    path=Path(__file__).with_name('models')/'pair-triangles-v1.pt'
    net=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
    net.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
    start=time.perf_counter()
    scanner=Scanner(6)
    batch=[]
    rows=[]
    for i,im in enumerate(crops(url,offset,seconds,hz=6)):
        if scanner.enabled:
            scanner.batch.append(im)
            if len(scanner.batch)==24:scanner.flush()
        if not i:batch.append(im)
        batch.append(im)
        if len(batch)==98:
            rows.extend(infer(net,batch,guard)[1:-1])
            del batch[:-2]
        if i%900==0:print(i,len(rows),flush=True)
    if len(batch)>1:
        batch.append(batch[-1])
        rows.extend(infer(net,batch,guard)[1:-1])
    assert len(rows)==seconds*6
    base=scanner.finish()
    elapsed=time.perf_counter()-start
    print('Opening recognized by original scanner',len(base['rows']),base.get('layout'),elapsed)
    np.savez_compressed(LAB/f'solo-{vod}-{offset}.npz',points=np.concatenate(rows),
        offsets=np.cumsum([0]+[len(r) for r in rows]),model=digest(path),
        vod=vod,start=offset,hz=6,elapsed=elapsed,baseline=len(base['rows']))


if __name__=='__main__':run()
