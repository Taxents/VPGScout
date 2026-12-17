"""Remove central measurements from continuous real tracks and try colour reversals."""
from collections import Counter,defaultdict
from itertools import combinations
from math import dist
import json,time
from .baseline import LAB,save
from .pair_crossing import resolve,signature
from .check_disc_centres import source,build
from .check_nexo_holdout import load
from .check_solo_paths import fixture


def trials(rows,frames,cuts):
    paths=defaultdict(dict)
    for t,(group,_) in enumerate(frames):
        labels={(x,y):k for x,y,q,_,_,_,k,s,*_ in rows[t].tolist() if s>=165 and q>=165 and 4<=k<=14}
        for x,y,k,q in group:
            if q:paths[k][t]=(x,y,labels.get((x,y)),q)
    last={}
    totals=Counter()
    for i,(group,_) in enumerate(frames):
        if i<6 or i+9>=len(frames) or any(t in cuts for t in range(i-6,i+10)):continue
        for p,q in combinations(group,2):
            keys=(p[2],q[2])
            if dist(p[:2],q[:2])>8 or i-last.get(keys,-20)<16:continue
            if any(t not in paths[k] for k in keys for t in range(i-6,i+10)):continue
            colours=[signature(paths[k],i-5,i) for k in keys]
            if not all(colours) or colours[0]==colours[1] or colours!=[signature(paths[k],i+4,i+9) for k in keys]:continue
            last[keys]=i
            for gap in (1,2,3):
                for swap in (False,True):
                    label=('reversed' if swap else 'clean')+str(gap)
                    totals[label+'_attempts']+=1
                    local=[]
                    samples=[]
                    for t in range(i-6,i+10):
                        a=rows[t].copy()
                        keep=[]
                        for x,y,k,v in frames[t][0]:
                            if k in keys and t>i:
                                m=(a[:,0]==x)&(a[:,1]==y)
                                if t<=i+gap:
                                    a=a[~m]
                                    continue
                                if swap:a[m,6]=colours[1-keys.index(k)]
                                k=-k-1
                            keep.append([x,y,k,v])
                        samples.append(a)
                        local.append([keep,[]])
                    for event in resolve(samples,local,set()):
                        if set(event['incoming'])!=set(keys):continue
                        good=all(l['dst']==-l['src']-1 for l in event['links'])
                        totals[label+('_correct' if good else '_wrong')]+=1
                        if good and not swap:
                            for l in event['links']:
                                for t,xy in enumerate(l['points'],i+1):
                                    err=dist(xy,paths[l['src']][t][:2])
                                    totals['pixels_sum']+=err
                                    totals['pixels_max']=max(totals['pixels_max'],err)
                                    totals['count']+=1
                        break
    return totals


def run():
    d,l,c,t=source()
    a,_,b,z,u=load(1654168)
    reports=[]
    for obj,(r,live,cuts,start) in zip(json.loads((LAB/'crowded-paths.json').read_bytes()),
                                      [(d['synth'],l,c,t),(a,b,z,u),(*fixture(False),1480)]):
        assert obj['start']==start
        f=build(r,live,cuts)['frames']
        cuts=set(cuts)|{i for i,v in enumerate(live) if not v}
        begin=time.perf_counter()
        events=resolve(r,f,cuts)
        elapsed=time.perf_counter()-begin
        hits=[]
        for i,k,h,x,y,v,w,*_ in obj['cases']:
            if v and w:continue
            if any(abs(e['first']-i)<=3 and dict(zip(e['incoming'],e['colours']))=={k:x,h:y} for e in events):hits.append(i)
        counts=trials(r,f,cuts)
        summary=dict(start=start,pairs=len(events),seconds=round(elapsed,3),prior_unresolved_hits=hits,
                     estimates=sum(len(l['points']) for e in events for l in e['links']),trials=counts)
        print(summary,flush=True)
        reports.append(dict(summary,events=events))
    save(LAB/'pair-crossing-audit.json',reports)


if __name__=='__main__':run()
