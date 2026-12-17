"""Hold out the selected marker and use the other team to check the clock."""
from collections import Counter
import numpy as np
from .check_full_opponent import sections,page,LAB,save
from .pair_shapes import classify,match


def run():
    data=page(LAB/'star-review.html')['solo']
    hits={p['i']:p['key'] for p in data['selected']['sightings']}
    rows=[]
    for start,a,b,result in sections():
        x,y=list(map(classify,a)),list(map(classify,b))
        ids=range(3,len(a)-3)
        scores={lag:sum(len(match(x[t][1],y[t+lag][0],[0,3])) for t in ids) for lag in range(-3,4)}
        lag=max(scores,key=scores.get)
        if scores[lag]<len(ids)*3 or scores[lag]<scores[0]*1.05:lag=0
        row=dict(start=start,lag=lag,scores=scores,stars=[],markers=[])
        for side in (0,1):
            total=Counter()
            for t in ids:
                i=start+t
                entries=data['frames'][i][side]
                if not entries:continue
                positions=np.array([p[:2] for p in entries])
                for dt in {0,lag,-3,3}:
                    paired={tuple(p[:2]) for p in match(positions,y[t+dt][1-side],[0,3])}
                    for u,v,k,q in entries:
                        mode='direct' if q else 'fill'
                        total[mode+str(dt)]+=int((u,v) in paired)
                        if dt==0:total[mode]+=1
                        if side==0 and hits.get(i)==k:
                            row['stars'].append([i,dt,int((u,v) in paired)])
            row['markers'].append(total)
        rows.append(row)
    for half in [0,1]:
        subset=[r for r in rows if (r['start']>=3000)==half]
        print(half,Counter(r['lag'] for r in subset))
        for mode in ('direct','fill'):
            print(mode,[(k,sum(c[mode+str(r['lag'] if k=='auto' else k)] for r in subset for c in r['markers'])) for k in ('',0,'auto',-3,3)])
        print('stars',[(k,sum(ok for r in subset for _,dt,ok in r['stars'] if dt==(r['lag'] if k=='auto' else k)),sum(1 for r in subset for _,dt,ok in r['stars'] if dt==0)) for k in (0,'auto',-3,3)])
    save(LAB/'opponent-lag.json',rows)


if __name__=='__main__':run()
