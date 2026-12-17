"""Paired and isolated loss trials on two original anonymous timelines."""
from collections import Counter
from datetime import datetime, timezone
import json,time
from .baseline import LAB,save
from .check_fragment_motion import load,experiment,continuity
from .path_cover import join,additional
from .fragment_motion import join as conservative
from .check_nexo_holdout import load as other
from .check_star_identity import page
from .replay_motion import distance


def check():
    reference=json.loads((LAB/'extended-evaluation.json').read_bytes())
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
        t=time.perf_counter()
        paths=join(s,raw,live,cuts)
        elapsed=time.perf_counter()-t
        added=[w for w in paths if w['method']=='path cover']
        stats=Counter()
        for w in added:
            for i,p in enumerate(w['points'],w['end']+1):
                stats['positions']+=1
                if i not in peer:continue
                q=peer[i][w['side']]
                if len(q)<5:continue
                stats['checked']+=1
                stats['near']+=any(distance(p,v)<=1.6 for v in q)
        print(name,len(paths),len(added),stats,elapsed,flush=True)
        trials={}
        for phase in (12,14,5,8):
            base=reference[name]
            previous=base['masked'] if phase==12 else base['pairs'][str(phase)]
            result=Counter()
            old=Counter()
            for n in range(1,7):
                trial=experiment(s,raw,live,cuts,n,pair=phase!=12,phase=phase,solver=join)
                result.update(trial)
                old.update(previous[str(n)])
            print(name,phase,result,'delta',result-old,flush=True)
            trials[phase]=dict(before=old,after=result)
        report[name]=dict(seconds=elapsed,extra=stats,trials=trials,added=added)
    output=LAB/('path-cover-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    save(output,report)
    print(output)
    failures=sum(t['after'].get('wrong_exit',0) for r in report.values() for t in r['trials'].values())
    if failures:
        raise SystemExit(f'Blocked: {failures} wrong fragment exits')


if __name__=='__main__':check()
