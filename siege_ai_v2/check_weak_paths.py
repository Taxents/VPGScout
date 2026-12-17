"""Hold out confident radar positions, retain only degraded peak evidence."""
from collections import Counter,defaultdict
import numpy as np
from .baseline import LAB,save
from .check_solo_paths import fixture,build,distance


def masked(records,live,cuts,original,seed):
    rng=np.random.default_rng(seed)
    paths=defaultdict(dict)
    for t,frame in enumerate(original):
        for side,group in enumerate(frame):
            for x,y,key,q in group:paths[side,key][t]=[x,y,q]
    plans=[]
    rows=records.copy()
    for i in (range(3170,5670,18) if seed<900 else range(183,2640,18)):
        gap=int(rng.integers(2,13))
        pool=[]
        for s,group in enumerate(original[i]):
            for x,y,key,q in group:
                path=paths[s,key]
                if all(t in path and path[t][2]>=200 for t in range(i-3,i+gap+3)):
                    pool.append((s,path))
        if not pool:continue
        side,path=pool[int(rng.integers(len(pool)))]
        for t in range(i,i+gap):
            row=records[t].copy()
            mask=(row[:,0]==path[t][0])&(row[:,1]==path[t][1])
            assert mask.sum()==1
            if rng.random()<.14:row=row[~mask]
            else:
                row[mask,side+2]=rng.integers(65,136)
                row[mask,6:10]=0
                row[mask,:2]=row[mask,:2].astype(int)+rng.integers(-1,2,2)
            rows[t]=row
        plans.append((i,side,path,gap))
    baseline=build(rows,live,cuts,refine=False)['frames']
    weak=[]
    recovered=build(rows,live,cuts,weak=weak)['frames']
    stats=Counter()
    errors=[]
    for i,s,path,gap in plans:
        stats['trials']+=1
        for label,frames in [('prior',baseline),('new',recovered)]:
            keys=[p[2] for p in frames[i-1][s] if p[:2]==path[i-1][:2]]
            if len(keys)!=1:continue
            filled=[p for t in range(i,i+gap) for p in frames[t][s] if p[2]==keys[0] and not p[3]]
            if len(filled)!=gap:continue
            stats[label]+=1
            if not any(p[2]==keys[0] and p[:2]==path[i+gap][:2] for p in frames[i+gap][s]):stats[label+'_wrong']+=1
            if label=='prior':
                if max(distance(p,path[i+j]) for j,p in enumerate(filled))>2:stats['prior_over_two']+=1
            if label=='new':
                err=max(distance(p,path[i+j]) for j,p in enumerate(filled))
                errors.append(err)
                if err>2:
                    stats['over_two']+=1
                    print('large residual',seed,i,gap,err,[(round(distance(p,path[i+j]),2),p[:2],path[i+j][:2]) for j,p in enumerate(filled)])
    return stats,errors


def compare(weak,frames):
    from .check_full_opponent import sections,supported
    from .pair_shapes import match,classify
    count=Counter()
    by_time=defaultdict(list)
    for side,items in enumerate(weak):
        for _,_,pts,hits in items:
            for t,p in pts.items():by_time[t,side].append(p[:2])
    for start,x,y,result in sections():
        if not supported(result):continue
        other=list(map(classify,y))
        for t in range(3,len(y)-3):
            for side in (0,1):
                ids=by_time[start+t,side]
                if not ids:continue
                positions=np.array([p[:2] for p in frames[start+t][side]])
                count['tested']+=len(ids)
                for lag in (-3,0,3):
                    pairs=match(positions,other[t+lag][1-side],[0,3])
                    count[str(lag)]+=sum(tuple(p[:2]) in ids for p in pairs)
    return dict(count)


if __name__=='__main__':
    r,l,c=fixture(False)
    old=build(r,l,c,refine=False)
    weak=[]
    out=build(r,l,c,weak=weak)
    total=Counter()
    errors=[]
    for seed in range(820,825):
        stats,err=masked(r,l,c,old['frames'],seed)
        total.update(stats)
        errors.extend(err)
        print(seed,stats,flush=True)
    stats=dict(added=[len(w) for w in weak],points=[sum(len(p) for _,_,p,h in w) for w in weak],
               support=compare(weak,out['frames']),masked=dict(total),p95=float(np.percentile(errors,95)))
    print(stats)
    save(LAB/'weak-paths.json',stats)
    holdout=Counter()
    residuals=[]
    for seed in range(931,936):
        stats,err=masked(r,l,c,old['frames'],seed)
        holdout.update(stats)
        residuals.extend(err)
    print('first-half controls',holdout,flush=True)
    save(LAB/'weak-holdout.json',dict(masked=dict(holdout),p95=float(np.percentile(residuals,95))))
