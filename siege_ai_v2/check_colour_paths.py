"""Evaluate alternate disc observations in the original Siege broadcast."""
from collections import Counter
import numpy as np
from .check_flight_radar import LAB,load,rows,page,save
from .colour_paths import propose,solve,merge,distance,corroborate,recover
from .check_camera_curve import inputs


def source():
    _,_,_,cam,temp=inputs()
    data=page(LAB/'edge-review.html')
    _,d=load('icon')
    tr=data['tracking']
    m=data['motion']
    for name in ('fills','replacements','marker_conflicts'):
        m[name]={int(i):v for i,v in m.get(name,{}).items()}
    blocked={(i,w['symbol']) for w in data['disputed_tracks'] for i in range(w['first'],w['last']+1)}
    with np.load(LAB/'colour-peaks.npz') as z:
        assert str(z['vod'])==data['vod'] and z['start']==tr['start'] and tr['fps']==6
        peaks=z['values']
    return data,d,blocked,cam,peaks


def mask(tr,m,live,blocked,cam,peaks):
    from .marker_witness import timing,aligned
    temp=rows('interleaved')
    scores=timing(tr,[v[:,:8] for v in temp[1::2]])
    obs=[{p[0]:p[1:] for p in f['team']} for f in tr['frames']]
    cuts=set(m['boundaries'])
    by_half=[]
    for lo,hi in ((0,2700),(2700,len(live))):
        counts=Counter()
        errors=[]
        large=[]
        for a in range(lo,hi-30,4):
            b=a+3+(a//4)%24
            if any(not live[t] or t in cuts for t in range(a,b+1)):continue
            if not aligned(scores,a,b):continue
            for k in obs[a].keys() & obs[b].keys():
                if any((t,k) in blocked for t in range(a,b+1)):continue
                counts['attempts']+=1
                def check(other):
                    occupied={t:{key:p for key,p in obs[t].items() if key not in (k,other)} for t in range(a,b+1)}
                    w=solve(k,a,b,{a:obs[a][k],b:obs[b][other]},occupied,peaks,cam.get(k,{}))
                    if w and corroborate(w,temp):return w
                w=check(k)
                if w:
                    counts['kept']+=1
                    for t,p in w['samples']:
                        if k not in obs[t] or obs[t][k][3]<.75:continue
                        err=distance(p,obs[t][k])
                        errors.append(err)
                        if err>2:large.append([a,b,k,t,round(err,2)])
                for other,q in obs[b].items():
                    if 1.8<=distance(q,obs[b][k])<=7 and q[3]>=.7:
                        counts['swaps']+=1
                        if check(other):counts['wrong']+=1
        by_half.append(dict(counts=counts,compared=len(errors),large=large,
            error=np.percentile(errors,[50,95,99,100]).round(3).tolist() if errors else []))
    return by_half


def check():
    data,d,blocked,cam,peaks=source()
    tr,m=data['tracking'],data['motion']
    from .marker_witness import timing
    from copy import deepcopy
    temp=rows('interleaved')
    scores=timing(tr,[v[:,:8] for v in temp[1::2]])
    for dt in (0,-9,9):
        offers=recover(tr,deepcopy(m),d['live'],blocked,np.roll(peaks,dt,axis=0),cam,temp,scores)
        print(dt,len(offers),sum(len(w['samples']) for w in offers),[(w['symbol'],w['left'],w['right']) for w in offers],flush=True)
    stats=mask(tr,m,d['live'],blocked,cam,peaks)
    for r in stats:print(r['counts'],r['compared'],r['error'],len(r['large']),r['large'][:5])
    save(LAB/'colour-peak-mask.json',stats)


if __name__=='__main__':check()

