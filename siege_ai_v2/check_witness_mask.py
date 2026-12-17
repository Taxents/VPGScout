"""Remove a role and primary peaks on intact second-half runs. Retain the temporal sensor."""
from collections import Counter,defaultdict
import numpy as np
from .baseline import LAB,save
from .check_paired_radar import fixture
from .radar_observations import read
from .replay_motion import build,distance
from .desktop_motion import paired_playback


def run():
    data,d=fixture()
    z=np.load(LAB/'witness.npz')
    assert z['track_key']==data['track_key']
    rows=np.split(z['points'],z['offsets'][1:-1])
    raw=read(LAB/'paired-radar.npz',data,d)
    tr=data['tracking']
    paths=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        for k,x,y,seg,q in f['team']:paths[k][i]=(x,y,seg,q)
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    cuts=set(build(data,d)['boundaries'])
    plans=[]
    rng=np.random.default_rng(952)
    for i in range(2850,len(rows)-36,26):
        n=int(rng.choice([4,6,9,12,16]))
        if any(t in cuts or not d['live'][t] for t in range(i-3,i+n+3)):continue
        available=[]
        for k,p in paths.items():
            segment=[p.get(t) for t in range(i-3,i+n+3)]
            if not all(segment) or len({v[2] for v in segment})!=1:continue
            if min(v[3] for v in segment)<.55 or any((t,k) in blocked for t in range(i-3,i+n+3)):continue
            available.append(k)
        if not available:continue
        for k in rng.choice(available,size=min(3,len(available)),replace=False).tolist():
            plans.append((k,i,n))
            for t in range(i,i+n):
                fr=tr['frames'][t]
                fr['team']=[v for v in fr['team'] if v[0]!=k]
                for h in (2*t,2*t+1):
                    a=raw[h]
                    raw[h]=a[(a[:,6]!=k)&(a[:,8]!=k)]
    results={}
    dual=np.load(LAB/'interleaved.npz')
    assert dual['track_key']==data['track_key']
    temporal=np.split(dual['points'],dual['offsets'][1:-1])
    for name,witness in [('single',None),('temporal',rows),('interleaved',None)]:
        data['motion']=build(data,d)
        m=paired_playback(data,d['live'],raw,witness=witness,
                          interleaved=temporal if name=='interleaved' else None)
        counts=Counter(attempts=len(plans))
        errors=[]
        for k,i,n in plans:
            pts=[(t,v[1:3]) for t in range(i,i+n)
                 for v in m['fills'].get(t,{}).get('team',[]) if v[0]==k]
            if not pts:continue
            assert len(pts)==n
            delta=[distance(xy,paths[k][t]) for t,xy in pts]
            counts['filled']+=1
            counts['over_2m']+=int(max(delta)>2)
            errors.extend(delta)
        results[name]=dict(counts,positions=len(errors),p95=float(np.percentile(errors,95)) if errors else None,
                           maximum=max(errors,default=None))
        print(name,results[name],flush=True)
    save(LAB/'interleaved-mask.json',results)


if __name__=='__main__':run()
