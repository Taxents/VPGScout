"""Compare against hidden radar readings and challenge plausible teammate exits."""
from collections import Counter,defaultdict
import numpy as np
from .check_flight_radar import LAB,load,rows,save
from .camera_curve import fit,distance
from .cross_view_motion import project_marks,separate


def inputs():
    data,d=load('blackout')
    tr=data['tracking']
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    # Fit the other kit using only its marker positions. Do not validate
    # interpolated geometry against any held-out same-team readings.
    hidden=dict(tr,frames=[dict(team=[]) for _ in tr['frames']])
    cam=separate(hidden,project_marks(hidden,d,rows('paired-radar'))[0],blocked)
    return data,d,blocked,cam,rows('interleaved')


def audit(data,d,blocked,cam,t):
    tr=data['tracking']
    f=tr['frames']
    obs={i:{p[0]:p[1:] for p in fr['team']} for i,fr in enumerate(f)}
    cuts=set(data['motion']['boundaries'])|set(d['cuts'])
    results=[]
    for lo,hi in [(0,len(f)//2),(len(f)//2,len(f))]:
        c=Counter()
        errs=[]
        wrong=[]
        wrong_start=[]
        large=[]
        for a in range(lo,hi-25,2):
            b=a+6+(a//2)%19
            if any(not d['live'][i] or i in cuts for i in range(a,b+1)):continue
            for k in obs[a].keys() & obs[b].keys():
                if any((i,k) in blocked for i in range(a,b+1)):continue
                q=cam[k]
                if sum(i in q for i in range(a+1,b))<.64*(b-a-1):continue
                left,right=obs[a][k],obs[b][k]
                masked={i:{j:p for j,p in obs[i].items() if j!=k} for i in range(a,b+1)}
                c['windows']+=1
                w=fit(k,a,b,left,right,q,t,masked)
                if w:
                    c['accepted']+=1
                    for i,p in w['samples']:
                        c['samples']+=1
                        if k not in obs[i] or obs[i][k][3]<.75:continue
                        e=distance(p,obs[i][k])
                        errs.append(e)
                        if e>2:
                            c['large']+=1
                            large.append([k,i,round(e,2)])
                        if any(distance(p,v)<e for v in masked[i].values()):c['other']+=1
                    i=(a+b)//2
                    faulty=[left[0]+14,left[1],left[2],.75]
                    if fit(k,a,b,left,right,q,t,masked,(i,faulty)):c['challenged_recovered']+=1
                for other,v in masked[a].items():
                    if v[3]<.7 or not 1.8<=distance(v,left)<=6:continue
                    c['start_swaps']+=1
                    empty={i:{j:p for j,p in u.items() if j!=other} for i,u in masked.items()}
                    if fit(k,a,b,v,right,q,t,empty):wrong_start.append([k,a,b,other])
                for other,v in masked[b].items():
                    if v[3]<.7 or not 1.8<=distance(v,right)<=6:continue
                    c['swaps']+=1
                    empty={i:{j:p for j,p in u.items() if j!=other} for i,u in masked.items()}
                    if fit(k,a,b,left,v,q,t,empty):wrong.append([k,a,b,other])
        results.append(dict(counts=c,compared=len(errs),wrong=wrong,wrong_start=wrong_start,large=large,
            errors=np.percentile(errs,[50,95,99,100]).round(3).tolist() if errs else []))
    return results


if __name__=='__main__':
    result=audit(*inputs())
    print([{k:v for k,v in x.items() if k!='large'} for x in result])
    save(LAB/'curve-mask.json',result)
