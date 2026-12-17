"""Anonymous disc/triangle radar audit on an independent 11v11 broadcaster."""
from collections import Counter
import json,time
import torch
import numpy as np
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .baseline import LAB,digest,save
from .check_temporal import measure,peaks
from .triangle_radar import clean
from .lineup_tracking import opponent_tracks,symbol_tracks
from .check_disc import DISCS,score


def evaluate(rows,d):
    filtered=[clean(peaks(r)) for r in rows]
    discs=opponent_tracks(filtered,6,d['live'],d['cuts'])
    triangles=symbol_tracks(filtered,6,live=d['live'],cuts=d['cuts'])
    play=[i for i,ok in enumerate(d['live']) if ok]
    check=Counter()
    for sec,points in DISCS.items():
        check.update(score(points,discs[(sec-42)*6]))
    return dict(samples=len(play),discs=sum(len(discs[i]) for i in play),
                triangles=sum(len(triangles[i]) for i in play),tracklets=len({p[2] for i in play for p in discs[i]}),
                disc_distribution=Counter(len(discs[i]) for i in play),triangle_distribution=Counter(len(triangles[i]) for i in play),
                both_eight=sum(min(len(discs[i]),len(triangles[i]))>=8 for i in play),
                all_positions=sum(len(discs[i])==len(triangles[i])==11 for i in play),labels=check)


def run():
    guard()
    torch.set_num_threads(2)
    d=json.loads((LAB/'anonymous-1656073'/'camera-control.json').read_text())
    assert d['match_id']==1656073 and d['offset']==42 and d['fps']==6 and len(d['live'])==6320
    weights=LAB/'radar-motion-triangles.pt'
    model=TemporalRadar()
    model.load_state_dict(torch.load(weights,map_location='cpu',weights_only=True))
    model.to('cuda',memory_format=torch.channels_last).eval()
    video='2955082351'
    url,_=resolve_twitch_hls_url(video,prefer_height=720)
    start=time.monotonic()
    batch=[]
    rows=[]
    for i,im in enumerate(crops(url,42,1054,hz=6)):
        if not i:batch.append(im)
        if i%900==0:print('Frames',i,flush=True)
        batch.append(im)
        if len(batch)==26:
            rows.extend(measure(model,batch))
            del batch[:-2]
        if i+1==len(d['live']):break
    batch.append(batch[-1])
    rows.extend(measure(model,batch))
    assert len(rows)==len(d['live'])
    np.savez_compressed(LAB/'anonymous-disc-motion.npz',points=np.concatenate(rows),
        offsets=np.cumsum([0]+[len(r) for r in rows]),model=digest(weights),vod=video,start=42,hz=6)
    report=evaluate(rows,d)
    print(report)
    save(LAB/'disc-match.json',dict(scope='Unverified anonymous tracking only',seconds=time.monotonic()-start,
        source=video,start=42,weights=digest(weights),report=report))


if __name__=='__main__':run()
