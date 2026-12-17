"""Cross-view check on isolated red HUD fragments. No player identities."""
import json
import numpy as np
from .baseline import LAB,save
from .replay_motion import distance,between,curve,stable_flanks,anonymous_continuity


def fragments(rows):
    # Build short reference fragments only where a step is unique in both
    # directions and consistent in both feeds, independent of the tested curve.
    previous=[]
    paths=[]
    for row in rows:
        def possible(a,b):
            return distance(a,b)<=2.65 and distance(a[2:],b[2:])<=2.65
        current=[]
        for point in row:
            cand=[path for path in previous if possible(path[-1],point)]
            if len(cand)==1 and sum(possible(cand[0][-1],q) for q in row)==1:
                path=cand[0]
            else:
                path=[]
                paths.append(path)
            path.append(point)
            current.append(path)
        previous=current
    return paths


def benchmark(windows):
    paths=[p for w in windows for p in fragments(w['matches'])]
    result={}
    for gap in (1,2,3,4,5,6):
        trials=kept=0
        scores=[]
        for p in paths:
            for i in range(2,len(p)-gap-3):
                j=i+gap+1
                trials+=1
                track={k:p[k][:2] for k in (i-2,i-1,i,j,j+1,j+2)}
                if not anonymous_continuity(track,i,j,6):continue
                if gap>3 and not stable_flanks(track,i,j,6):continue
                proposals=[]
                for t in range(i+1,j):
                    line=between(track[i],track[j],(t-i)/(j-i))
                    cubic=curve(track,i,j,t)
                    if gap>3 and distance(cubic,line)>.8:break
                    proposals.append([distance(x,p[t][2:]) for x in (p[t][:2],track[i],line,cubic)])
                if len(proposals)!=gap:continue
                kept+=1
                scores.extend(proposals)
        stats=dict(windows=trials,accepted=kept,samples=len(scores))
        if scores:
            for label,v in zip(('sensor_difference','hold','linear','hermite'),np.array(scores).T):
                stats[label]=dict(median=round(float(np.median(v)),3),p95=round(float(np.percentile(v,95)),3),
                                  over_2m=int((v>2).sum()))
        result[gap]=stats
    return result


if __name__=='__main__':
    source=json.loads((LAB/'pair-review.json').read_text(encoding='utf-8-sig'))
    report=benchmark(source['windows'])
    save(LAB/'pair-gaps.json',report)
    for k,v in report.items():print(k,v)
