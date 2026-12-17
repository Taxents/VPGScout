"""Recheck the banner, hidden HUD and small radar states without keeping footage."""
from collections import Counter
import json,time
import torch
import numpy as np
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .baseline import LAB,digest,save
from .check_temporal import measure
from .anonymous_geometry import geometry
from .check_disc import DISCS,score
from .registered_radar import RegisteredScanner


def audit(rows,d,states):
    cuts=set(d['cuts'])
    disc_hits=Counter()
    for i in range(1,len(states)):
        if states[i]!=states[i-1]:cuts.add(i)
    live=[bool(s and ok) for s,ok in zip(states,d['live'],strict=True)]
    tri,disc=geometry(rows,live,cuts)
    for sec,points in DISCS.items():disc_hits.update(score(points,disc[(sec-42)*6]))
    report={}
    for mode in (0,1,2):
        subset=[i for i,ok in enumerate(d['live']) if ok and states[i]==mode]
        report[mode]=dict(samples=len(subset),triangles=sum(len(tri[i]) for i in subset),
                       discs=sum(len(disc[i]) for i in subset),
                       both_eight=sum(min(len(tri[i]),len(disc[i]))>=8 for i in subset),
                       excess=sum(int((rows[i][:,2]>=215).sum()>11) for i in subset))
    return dict(by_layout=report,disc_check=disc_hits,transitions=len(cuts-set(d['cuts'])))


def run(fade=False):
    guard()
    torch.set_num_threads(2)
    d=json.loads((LAB/'anonymous-1656073'/'camera-control.json').read_text())
    assert d['match_id']==1656073 and d['offset']==42 and d['fps']==6 and len(d['live'])==6320
    weights=LAB/('radar-fade.pt' if fade else 'radar-motion-triangles.pt')
    stem='registered-fade' if fade else 'registered-disc'
    model=TemporalRadar()
    model.load_state_dict(torch.load(weights,map_location='cpu',weights_only=True))
    model.to('cuda',memory_format=torch.channels_last).eval()
    video='2955082351'
    url,_=resolve_twitch_hls_url(video,prefer_height=720)
    start=time.monotonic()
    scan=RegisteredScanner(lambda images:measure(model,images))
    cuts=set(d['cuts'])
    for i,im in enumerate(crops(url,42,1054,hz=6,wide=True)):
        scan.append(im,wide=True,cut=i in cuts)
        if i%900==0:print('Source frame',i,flush=True)
        if i+1==len(d['live']):break
    rows,states,evidence=scan.finish()
    stem+='-stream'
    assert len(rows)==len(d['live'])
    np.savez_compressed(LAB/(stem+'.npz'),points=np.concatenate(rows),states=states,evidence=evidence,
        offsets=np.cumsum([0]+[len(r) for r in rows]),model=digest(weights),vod=video,start=42,hz=6)
    report=audit(rows,d,states)
    print(report)
    save(LAB/(stem+'.json'),dict(report=report,seconds=time.monotonic()-start))


if __name__=='__main__':
    import sys
    run('--fade' in sys.argv)
