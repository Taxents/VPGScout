"""Reproduce the display layer and simulate loss of strong red contrast."""
from .check_pair_crossing import source,fixture,load,LAB,save,build
from .lineup_report import write_view
from .check_star_identity import page
from .contrast_paths import recover
import numpy as np
from collections import Counter
import time


def mask(rows,frames,live,cuts):
    altered=list(rows)
    windows={}
    for i in range(32,len(rows)-28,37):
        gap=(7,10,14)[(i//37)%3]
        if not all(live[i-5:i+gap+5]):continue
        if any(t in cuts for t in range(i-5,i+gap+5)):continue
        if min(len(frames[t][1]) for t in range(i-2,i+gap+2))<8:continue
        for t in range(i,i+gap):
            a=rows[t].copy()
            # Preserve the peak locations and detector scores, attenuate only colour evidence.
            a[a[:,3]>=145,10:13]=[100,100,114]
            altered[t]=a
            windows[t]=i
    out=build(altered,live,cuts)
    stats=Counter(windows=len(set(windows.values())))
    def reference(t,s,key):
        p,=[v for v in out['frames'][t][s] if v[2]==key]
        return next((v[2] for v in frames[t][s] if v[:2]==p[:2] and v[3]),None)
    for link in out.get('contrast',[]):
        lo,hi,s=link['end'],link['start'],link['side']
        if not all(t in windows for t in range(lo+1,hi)):continue
        a=reference(lo,s,link['src'])
        b=reference(hi,s,link['dst'])
        if a is None or b is None:continue
        stats['returns']+=1
        if a!=b:
            stats['fragment_change']+=1
            if any(v[2]==a for v in frames[hi][s]):stats['wrong']+=1
            continue
        stats['same']+=1
        for t,xy in enumerate(link['points'],lo+1):
            p,=[v for v in frames[t][s] if v[2]==a]
            if p[3]:stats['exact' if p[:2]==xy else 'different']+=1
    return stats


def run():
    d,l,c,t=source()
    a,extra,b,z,u=load(1654168)
    results={}
    for name,(r,live,cuts,start) in zip(('villarreal','mindset','noir'),
        [(d['synth'],l,c,t),(a,b,z,u),(*fixture(False),1480)]):
        data=page(LAB/('crossing-'+name+'.html'))
        s=data['solo']
        f=s['frames'][:len(r)]
        before=time.perf_counter()
        paths=recover(r,f,live,cuts)
        elapsed=time.perf_counter()-before
        change=Counter()
        for p in paths:
            for j in range(p['end']+1,p['start']):
                assert live[j] and j not in cuts
                change[j,p['side']]+=1
                assert len(f[j][p['side']])+change[j,p['side']]<=11
        s['contrast']=paths
        write_view(data,LAB/('contrast-'+name+'.html'))
        tests=mask(r,f,live,cuts)
        result=dict(links=len(paths),added=sum(change.values()),seconds=round(elapsed,3),
                    blank_recovered=sum(not any(f[j]) for j in {k[0] for k in change}),
                    by_side=[sum(v for (j,a),v in change.items() if a==side) for side in (0,1)],
                    stress=tests)
        print(name,result,flush=True)
        results[name]=result
    save(LAB/'contrast-results.json',results)


if __name__=='__main__':run()
