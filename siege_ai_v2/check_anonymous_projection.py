"""Cross-team evaluation. Triangles withheld from all camera transforms."""
import json
from collections import Counter
import numpy as np
from .baseline import LAB,digest,save
from .anonymous_projection import learn,infer,match,supplement
from .hud_recovery import recover_layout


def agreement(samples,rows,accepted,stop,minimum,lag=0):
    distances=[]
    stats=Counter()
    for i in range(stop,len(rows)-lag):
        if not accepted[i] or not samples[i]:continue
        row=rows[i+lag]
        targets=row[row[:,2]>=215,:2].astype(float)
        if not minimum<=len(targets)<=11:continue
        _,_,errors=match(np.asarray(samples[i]),targets,3)
        stats.update(frames=1,projected=len(samples[i]),hits=len(errors),targets=len(targets))
        distances.extend(errors)
    return dict(**stats,median_hit=float(np.median(distances)) if distances else None)


def dropout(samples,rows,accepted,cuts,stop):
    """Hide a contiguous half of each clear triangle formation, rotating the missing side.
    Use identical frames and target masks for the two-second offset comparison.
    """
    totals=Counter()
    for i in range(stop+12,len(rows)):
        if (not all(accepted[i-12:i+1]) or any(t in cuts for t in range(i-11,i+1))
            or not samples[i] or not samples[i-12]):continue
        row=rows[i]
        dots=row[row[:,2]>=215,:2].astype(float)
        if not 10<=len(dots)<=11:continue
        order=np.argsort(dots[:,(i//6)%2])
        if i//12%2:order=order[::-1]
        masked=dots[order[:5]]
        frame=[[*p,None,'unlinked'] for p in dots[order[5:]]]
        totals.update(frames=1,hidden=5)
        for label,j in [('aligned',i),('shifted',i-12)]:
            extra=supplement([frame],[samples[j]])[0][len(frame):]
            guesses=np.asarray([p[:2] for p in extra]).reshape(-1,2)
            _,_,errors=match(guesses,masked,3)
            totals[label+'_added']+=len(extra)
            totals[label+'_matched']+=len(errors)
    return dict(totals)


def run():
    src=LAB/'registered-fade-stream.npz'
    d=json.loads((LAB/'anonymous-1656073'/'camera-control.json').read_text())
    body=json.loads((LAB/'anonymous-feet.json').read_text())
    with np.load(src,allow_pickle=False) as z:
        if (body['source']!=digest(src) or not np.array_equal(body['signatures'],z['evidence'])
            or d['match_id']!=1656073 or d['fps']!=int(z['hz']) or d['offset']!=int(z['start'])
            or str(z['vod'])!='2955082351'):raise ValueError('Different source')
        p=z['points']
        off=z['offsets']
        s=z['states']
    rows=[p[a:b] for a,b in zip(off,off[1:])]
    f=recover_layout(rows,s,d['live'],d['cuts'])
    b=set(d['cuts'])|{i for i in range(1,len(f)) if f[i]!=f[i-1]}
    accepted=[bool(m and ok) for m,ok in zip(f,d['live'],strict=True)]
    stop=3000
    model=learn(body['rows'],rows,accepted,stop)
    if not model:raise ValueError('No unambiguous fit')
    samples,fits=infer(body['rows'],rows,accepted,b,model)
    print(model,flush=True)
    stats=dict(coverage=sum(bool(x) for x in samples),positions=sum(map(len,samples)),
               fitted=sum(bool(x) for x in fits),live=sum(d['live']),faint=samples[2748],
               blank=sum(map(len,samples[2160:2178])))
    for n in (8,10,11):
        stats[str(n)]=agreement(samples,rows,accepted,stop,n)
        stats[str(n)+'_shifted']=agreement(samples,rows,accepted,stop,n,12)
    stats["dropout"]=dropout(samples,rows,accepted,b,stop)
    print(stats)
    save(LAB/'anonymous-projections.json',dict(samples=samples,model=model,source=digest(src),
        camera=digest(LAB/'anonymous-feet.json'),stats=stats))


if __name__=='__main__':run()
