"""Remove a random primary triangle for 3–9 ticks. Test the other reader against its original path."""
import numpy as np
from collections import Counter,defaultdict
from math import dist
from .baseline import LAB,save
from .check_transparency import load,OUTPUT,fixture,build,targets,evaluate
from .replay_motion import distance


def test(rows,extra,live,cuts,base,seed):
    rng=np.random.default_rng(seed)
    paths=defaultdict(dict)
    for i,(group,_) in enumerate(base):
        for x,y,k,q in group:paths[k][i]=[x,y,q]
    plans=[]
    masked=rows.copy()
    for i in range(3170,5650,16):
        n=int(rng.integers(3,10))
        pool=[paths[k] for x,y,k,q in base[i][0] if all(t in paths[k] and paths[k][t][2]>=160
              for t in range(i-3,i+n+3))]
        if not pool:continue
        path=pool[int(rng.integers(len(pool)))]
        for t in range(i,i+n):
            row=rows[t]
            masked[t]=row[(row[:,0]!=path[t][0])|(row[:,1]!=path[t][1])]
        plans.append((i,n,path))
    before=build(masked,live,cuts)['frames']
    after=build(masked,live,cuts,extra=extra)['frames']
    scores=Counter()
    residuals=[]
    for i,n,path in plans:
        scores['passages']+=1
        keys={p[2] for t in (i-1,i+n) for p in before[t][0] if p[:2]==path[t][:2]}
        if not keys:continue
        errs=[]
        for t in range(i,i+n):
            orig=before[t][0]
            points=after[t][0]
            assert points[:len(orig)]==orig
            proposed=[p for p in points[len(orig):] if p[2] in keys]
            prior=any(p[2] in keys for p in orig)
            scores['missing']+=not prior
            if len(proposed)>1:scores['duplicate']+=1
            for p in proposed:
                e=distance(p,path[t])
                errs.append(e)
                if e>2:scores['over_two']+=1
                if any(distance(p,q)+.15<e for q in base[t][0] if q[3]):scores['closer_other']+=1
        if errs:
            scores['helped']+=1
            scores['complete']+=len(errs)==n
            scores['restored']+=len(errs)
            residuals.extend(errs)
    return scores,residuals


def run():
    r,l,c=fixture(False)
    extra=load('transparent-full.npz',OUTPUT,528)
    base=build(r,l,c)
    plus=build(r,l,c,extra=extra)
    report=evaluate(r,l,c,targets(),base,extra)
    assert plus['ball']==base['ball']
    for i,(f,g) in enumerate(zip(base['frames'],plus['frames'])):
        assert g[0][:len(f[0])]==f[0] and g[1]==f[1]
        assert len(g[0])<=11 and len(set(p[2] for p in g[0]))==len(g[0])
        if i in c and i:assert not {p[2] for p in g[0]}.intersection(p[2] for p in plus['frames'][i-1][0])
        if not l[i]:assert not g[0]
    totals=Counter()
    errors=[]
    for seed in range(111,116):
        counts,err=test(r,extra,l,c,base['frames'],seed)
        print(seed,counts,flush=True)
        totals.update(counts)
        errors.extend(err)
    report.update(masked=dict(totals),residuals=np.percentile(errors,[50,95,100]).tolist(),
                  active=plus['live'],both=plus['both_eight'],all_players=plus['complete'],
                  added=plus['stats'][0]['extended'])
    print(report,flush=True)
    save(LAB/'extension-metrics.json',report)


if __name__=='__main__':run()
