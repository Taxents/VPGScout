"""Second-half coverage, displaced-time comparison and off-HUD negatives."""
from collections import Counter
import numpy as np
from .baseline import LAB,digest,save
from .check_solo_paths import fixture,build
from .check_full_opponent import sections
from .pair_shapes import classify,match,supported
from .train_transparency import MODEL,OUTPUT
from .solo_radar import chains


def load(name,model,left):
    p=np.load(LAB/name)
    assert p['model']==digest(model) and p['hz']==6 and p['left']==left and p['vod']=='2953157619'
    return np.split(p['points'],p['offsets'][1:-1])


def targets():
    windows=[]
    for i,_,y,a in sections():
        if i>=3168 and supported(a):
            windows.append((i,[classify(row) for row in y]))
    return windows


def evaluate(rows,live,cuts,windows,baseline=None,extra=None):
    out=build(rows,live,cuts,extra=extra)
    if not out:return dict(unsupported=True)
    stats=[]
    for s in (0,1):
        m=Counter()
        for start,other in windows:
            for j in range(3,len(other)-3):
                i=start+j
                if not live[i]:continue
                g=out['frames'][i][s]
                previous=baseline['frames'][i][s] if baseline else []
                points=np.array([p[:2] for p in g])
                m['frames']+=1
                m['total']+=len(g)
                m['eleven']+=len(g)==11
                m['visible']+=sum(bool(p[3]) for p in g)
                m['other']+=len(other[j][1-s])
                if not g:continue
                paired={label:{tuple(p[:2]) for p in match(points,other[j+dt][k],[0,3])}
                       for label,dt,k in [('aligned',0,1-s),('early',-3,1-s),('late',3,1-s),('wrong',0,s)]}
                for p in g:
                    new=all(np.hypot(p[0]-x,p[1]-y)>2 for x,y,*_ in previous)
                    if new:m['extra']+=1
                    for label,hits in paired.items():
                        if tuple(p[:2]) in hits:
                            m[label]+=1
                            if new:m['extra_'+label]+=1
        stats.append(dict(m))
    totals=[len(a)+len(b) for (a,b),ok in zip(out['frames'][3168:],live[3168:]) if ok]
    return dict(median=float(np.median(totals)),complete=totals.count(22),sides=stats,
                overfull=[s['overfull'] for s in out['stats']])


def negatives(rows):
    out=[]
    for c in (2,3):
        points=[[(int(p[0]),int(p[1]),int(p[c])) for p in row if p[c]>=145] for row in rows]
        out.append(dict(peaks=sum(map(len,points)),persistent=sum(map(len,chains(points)))))
    return out


if __name__=='__main__':
    r,l,c=fixture(False)
    baseline=build(r,l,c)
    windows=targets()
    new=load('transparent-full.npz',OUTPUT,528)
    assert len(new)==len(r)
    results={}
    for name,rows,model in [('old',r,MODEL),('new',new,OUTPUT)]:
        metric=evaluate(rows,l,c,windows,baseline)
        metric['negatives']=negatives(load(f'transparent-empty-{name}.npz',model,276))
        results[name]=metric
        print(name,metric,flush=True)
    save(LAB/'transparent-metrics.json',results)
