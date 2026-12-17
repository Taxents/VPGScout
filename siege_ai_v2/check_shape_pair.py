"""Cross-channel shape comparison on synchronized Clubs footage. Numeric peaks only."""
import time,torch,numpy as np
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .check_temporal import measure
from .check_pair_motion import pair,STARTS,paired_time
from .baseline import LAB,digest,save


def run(challenger=False,transfer=False):
    challenger=challenger or transfer
    guard()
    torch.set_num_threads(2)
    info=pair()
    for j,v in enumerate(info['views']):
        if challenger and not j:continue
        url,_=resolve_twitch_hls_url(v['vod'],prefer_height=720)
        weights=LAB/('radar-motion-1.pt' if j else 'radar-fade.pt')
        if challenger:weights=LAB/'radar-colour-discs.pt'
        if transfer:weights=LAB/'radar-transfer.pt'
        model=TemporalRadar()
        model.load_state_dict(torch.load(weights,map_location='cpu',weights_only=True))
        model.to('cuda',memory_format=torch.channels_last).eval()
        for start in STARTS:
            guard()
            offset=round(paired_time(info['periods'],start),3) if j else start
            t=time.perf_counter()
            batch=[]
            rows=[]
            for im in crops(url,offset,32,hz=6):
                if not batch:batch.append(im)
                batch.append(im)
                if len(batch)==26:
                    rows.extend(measure(model,batch))
                    del batch[:-2]
            batch.append(batch[-1])
            rows.extend(measure(model,batch))
            assert len(rows)==192
            points=np.concatenate(rows)
            print(v['vod'],start,round(time.perf_counter()-t,2),[(points[:,k]>160).sum()/192 for k in (2,3,4)],flush=True)
            np.savez_compressed(LAB/f'shape-{start}-{3 if transfer else 2 if challenger else j}.npz',points=points,
                offsets=np.cumsum([0]+[len(r) for r in rows]),model=digest(weights),
                vod=v['vod'],start=offset,hz=6)


if __name__=='__main__':
    import sys
    run('--challenger' in sys.argv,'--transfer' in sys.argv)
