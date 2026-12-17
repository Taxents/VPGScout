"""Mask one anonymous marker, split its key, then try to recover movement without it."""
from collections import Counter
import numpy as np
from .baseline import LAB,save
from .fragment_motion import join
from .check_peer_motion import load,continuity
from .replay_motion import distance,between


def experiment(s,raw,live,cuts,n,*,pair=False,phase=12,solver=join,observe=None):
    frames=[[[],[]] for _ in live]
    labels={}
    truth={}
    ends={}
    remap={}
    next_key=0
    blind=list(raw)
    stats=Counter()
    for i,fr in enumerate(s['frames']):
        for k,group in enumerate(fr):
            if i>=3 and i%18==phase and i+n+2<len(live):
                span=range(i-3,i+n+3)
                if all(live[j] and j not in cuts for j in span):
                    obs=[{p[2]:p for p in s['frames'][j][k] if p[3]>=190} for j in span]
                    keys=sorted(set.intersection(*(set(d) for d in obs)))
                    if pair:
                        from itertools import combinations
                        def closest(keys):
                            x,y=keys
                            return min(distance(row[x],row[y]) for row in obs)
                        choices=min(combinations(keys,2),key=closest,default=None)
                        chosen=choices if choices and closest(choices)<7 else []
                    else:chosen=[keys[(i//18+k)%len(keys)]] if keys else []
                    for key in chosen:
                        src=remap[k,key]
                        truth[i,k,src]=[d[key] for d in obs[3:3+n]]
                        ends[i,k,src]=key
                        a,b=obs[2][key],obs[3+n][key]
                        err=[distance(between(a[:2],b[:2],j/(n+1)),p) for j,p in enumerate(truth[i,k,src],1)]
                        stats['oracle']+=max(err)<=1.6
                        for j in range(i,i+n):labels.setdefault((j,k),set()).add(key)
                        del remap[k,key]
            for p in group:
                if p[2] in labels.get((i,k),()):
                    keep=np.linalg.norm(blind[i][:,:2].astype(float)-p[:2],axis=1)>4
                    blind[i]=blind[i][keep]
                    continue
                if (k,p[2]) not in remap:
                    remap[k,p[2]]=next_key
                    next_key+=1
                frames[i][k].append([*p[:2],remap[k,p[2]],p[3]])
    stats['windows']=len(truth)
    results=solver(dict(frames=frames),blind,live,cuts)
    if observe is not None:
        observe(ends,truth,results)
    for w in results:
        a,k=w['end']+1,w['side']
        idx=a,k,w['src']
        if idx not in ends:continue
        stats['attempted']+=1
        key=ends[idx]
        right=next(q[2] for p,q in zip(s['frames'][a+n][k],frames[a+n][k]) if p[2]==key)
        if w['start']!=a+n or right!=w['dst']:
            print('wrong exit',a,k,w,truth[idx])
            stats['wrong_exit']+=1
            continue
        errors=[distance(p,q) for p,q in zip(w['points'],truth[idx])]
        stats['accurate']+=max(errors)<=1.6
        stats['accepted']+=1
    return stats


def check():
    from .check_nexo_holdout import load as other
    from .check_star_identity import page
    from .lineup_report import write_view
    from .peer_motion import supplement
    report={}
    for name in ('noir','mindset'):
        if name=='noir':
            data,peer,live,cuts,raw=load()
        else:
            raw,extra,live,cuts,start=other(1654168)
            data=page(LAB/'seven-mindset.html')
            assert data['solo']['start']==start
            peer={}
        s=data['solo']
        results={n:experiment(s,raw,live,cuts,n) for n in range(1,7)}
        pairs={phase:{n:experiment(s,raw,live,cuts,n,pair=True,phase=phase) for n in range(1,7)}
               for phase in (5,8,14)}
        print(name,'pairs',pairs,flush=True)
        assert not any(v['wrong_exit'] for r in pairs.values() for v in r.values())
        print(name,results)
        assert all(not v['wrong_exit'] and v['accurate']>=.9*v['attempted'] and
                   v['accepted']>0 for v in results.values())
        paths=join(s,raw,live,cuts)
        s['peer_paths']=dict(paths=[dict(first=w['end']+1,side=w['side'],points=w['points']) for w in paths])
        stats=continuity(s,live,cuts)
        s.pop('peer_paths')
        s['contrast']=[*s.get('contrast',()),*paths]
        report[name]=dict(masked=results,pairs=pairs,paths=len(paths),positions=sum(len(w['points']) for w in paths),counts=stats)
        if peer:
            recovered=supplement(s,peer,live,cuts,raw)
            s['peer_paths']=dict(analysis_eligible=False,paths=recovered)
            report[name]['combined']=continuity(s,live,cuts)
            from .anonymous_preview import export
            from .check_peer_motion import REFERENCE
            source=next(REFERENCE.glob('auto_1664581*/match_analysis.json'))
            layer=export(source,data)
            assert {k for k,_ in layer['anonymous']}=={0,1}
            save(LAB/'extended-native.json',layer)
            # Old camera suggestions predate the new fragment reservations.
            s.pop('camera_paths',None)
        write_view(data,LAB/f'extended-{name}.html')
        print(report[name])
    save(LAB/'extended-evaluation.json',report)


if __name__=='__main__':check()

