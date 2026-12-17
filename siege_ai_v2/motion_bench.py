"""Mask continuous visible radar spans, then replay the same gaps through production filters."""
import json
from random import Random
import numpy as np
from .baseline import LAB,save
from .replay_motion import build,tracks,distance,between,curve


def summary(errors):
    if not errors:return None
    return dict(n=len(errors),**{f'p{k}':round(float(np.percentile(errors,k)),3) for k in (50,95,99)},
                over_2m=sum(x>2 for x in errors))


def evaluate(data,d,kind,gap,seed=11):
    rng=Random(seed)
    tr=data['tracking']
    paths=tracks(tr,kind)
    frames=[f.copy() for f in tr['frames']]
    masks=[]
    cuts=set(d['cuts'])
    keys=list(paths)
    lookup=lambda p:(p[0],p[3]) if kind=='team' else p[2]
    for i in range(rng.randrange(gap+2),len(frames)-gap-1,gap+2):
        j=i+gap+1
        if not all(d['live'][i:j+1]) or cuts.intersection(range(i+1,j+1)):continue
        rng.shuffle(keys)
        key=next((k for k in keys if all(t in paths[k] for t in range(i,j+1))),None)
        if key is None:continue
        masks.append((key,i,j))
        for t in range(i+1,j):
            frames[t][kind]=None if kind=='ball' else [p for p in frames[t][kind] if lookup(p)!=key]
    masked=dict(data,tracking=dict(tr,frames=frames))
    out=build(masked,d)['fills']
    linear,hermite,accepted,paired,peaks=[],[],[],[],[]
    for key,i,j in masks:
        path=paths[key]
        local=[]
        for t in range(i+1,j):
            truth=path[t]
            base=between(path[i],path[j],(t-i)/(j-i))
            linear.append(distance(base,truth))
            cubic=curve(path,i,j,t) if not cuts.intersection((i-1,i,j+1,j+2)) and i>=2 and j+2<len(frames) and all(d['live'][i-2:j+3]) else base
            hermite.append(distance(cubic,truth))
            row=out.get(t,{}).get(kind)
            recovered=row if kind=='ball' else next((p[1:3] if kind=='team' else p[:2] for p in row or [] if lookup(p)==key),None)
            if recovered is not None:
                local.append(distance(recovered,truth))
                paired.append(linear[-1])
        if local:
            assert len(local)==gap
            accepted.extend(local)
            peaks.append(max(local))
    return dict(masked_spans=len(masks),accepted_spans=len(peaks),linear=summary(linear),cubic=summary(hermite),
                production=summary(accepted),paired_linear=summary(paired),worst_per_span=summary(peaks))


def run():
    root=LAB/'radar-worker'/json.loads((LAB/'radar-worker.json').read_text())['run_id']
    data=json.JSONDecoder().raw_decode((root/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    d=json.loads((root/'camera-control.json').read_text())
    scores={}
    for kind in ('team','other','ball'):
        for gap in ((1,2,4,8,15) if kind=='ball' else (1,2,3,4,5,6,12,24)):
            r=evaluate(data,d,kind,gap)
            scores[f'{kind}_{gap}']=r
            print(kind,gap,r['masked_spans'],r['accepted_spans'],*((r[k] or {}).get('p95') for k in ('linear','cubic','production','paired_linear')),flush=True)
    save(LAB/'masked-motion.json',dict(fixture=data['match_id'],track_key=data['track_key'],fps=d['fps'],
         unit='pitch metres relative to recorded dots, visible spans only',scores=scores))


if __name__=='__main__':run()
