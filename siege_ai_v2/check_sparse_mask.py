"""Mask long observed tracks, then thin the staggered reader without seeing the answers."""
from collections import defaultdict,Counter
import numpy as np
from .check_interleaved import inputs,LAB,save
from .sparse_motion import solve,check,distance


def run():
    data,d,raw,temporal=inputs()
    tr=data['tracking']
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        for k,x,y,seg,q in f['team']:
            paths[k][i]=occupied[i][k]=(x,y,seg,q)
    rng=np.random.default_rng(535126)
    results={}
    for n in (8,16,24,36,48):
        trials=Counter()
        errors=[]
        for a in range(2850,len(tr['frames'])-n-3,n+5):
            b=a+n+1
            if any(not d['live'][i] or i in d['cuts'] for i in range(a-1,b+2)):continue
            for k,path in paths.items():
                if any((i,k) in blocked or i not in path or path[i][3]<.6 or
                       path[i][2]!=path[a-1][2] for i in range(a-1,b+2)):continue
                trials['tested']+=1
                masked={i:{key:p for key,p in occupied[i].items() if key!=k} for i in range(a,b+1)}
                samples={j:temporal[j] if rng.random()<.54 else temporal[j][:0] for j in range(2*a+1,2*b+1)}
                anchors={i:path[i] for i in (a-1,a,b,b+1)}
                w=solve(k,a,b,anchors,masked,samples,{})
                if not w:continue
                trials['paths']+=1
                hits=check(w,raw)
                # Regular readings share pixels with the labels. Measure errors
                # on every proposed path before accepting or rejecting it.
                if hits:trials['with_regular_checks']+=1
                errors.extend(distance(p,path[i]) for i,p in w['samples'])
        results[n]=dict(trials=trials,points=len(errors),over_two=sum(e>2 for e in errors),
            metres=np.percentile(errors,[50,95,100]).round(3).tolist() if errors else [])
    print(results)
    save(LAB/'sparse-mask.json',results)


if __name__=='__main__':run()
