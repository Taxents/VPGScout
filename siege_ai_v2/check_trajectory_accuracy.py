"""Second-half reconstruction stress test. Hold out the original observation at each target time."""
from collections import defaultdict,Counter
import numpy as np
from .baseline import LAB,save
from .check_trajectory import sources
from .trajectory import evidence,resolve
from .replay_motion import distance,between


def evaluate(data,d,rows):
    tr=data['tracking']
    frames=tr['frames']
    cuts=set(d['cuts'])
    paths=defaultdict(dict)
    for i,f in enumerate(frames):
        if i<2700 or not d['live'][i]:continue
        for k,x,y,seg,q in f['team']:
            if q>=.82:paths[k,seg][i]=(x,y,q)
    grouped=evidence(rows)
    out={}
    for length in (1,3,6,12,24,42):
        errors=[]
        worst=[]
        baseline=[]
        attempts=0
        roles=Counter()
        for (k,seg),path in paths.items():
            previous=-1
            for i,a in path.items():
                j=i+length+1
                if i<=previous or j not in path:continue
                if any(t in cuts or not d['live'][t] for t in range(i+1,j+1)):continue
                targets=[t for t in range(i+1,j) if t in path]
                if len(targets)<.6*length:continue
                previous=j-1
                b=path[j]
                attempts+=1
                # Exclude every original six-Hz detection between anchors. The
                # auxiliary streams still saw the scene, as for a failed colour
                # classification. This is not a test of total HUD disappearance.
                pool={t:grouped[k].get(t,[]) for t in range(i*4+3,j*4+2) if t%4!=2}
                r=resolve((i*4+2,*a),(j*4+2,*b),pool,24,length>5)
                if not r:continue
                pred,peaks=r
                err=[]
                for t in targets:
                    err.append(distance(pred[t*4+2],path[t]))
                    baseline.append(distance(between(a[:2],b[:2],(t-i)/(j-i)),path[t]))
                worst.append((max(err),i,k))
                errors.extend(err)
                roles[k]+=1
        if not errors:continue
        def metrics(v):
            return dict(median=round(float(np.median(v)),3),p95=round(float(np.percentile(v,95)),3),
                        over_2m=sum(x>2 for x in v),maximum=round(max(v),3))
        out[length]=dict(attempts=attempts,accepted=len(worst),samples=len(errors),estimate=metrics(errors),
                         linear=metrics(baseline),roles=roles,worst=sorted(worst,reverse=True)[:5])
        print(length,attempts,len(worst),len(errors),metrics(errors),metrics(baseline),flush=True)
    return out


if __name__=='__main__':
    data,d,rows=sources()
    save(LAB/'trajectory-accuracy.json',dict(fixture=data['match_id'],start_frame=2700,
        scope='Second-half strong radar reference. Auxiliary models see intervening footage. Nominal pitch metres.',
        results=evaluate(data,d,rows)))
