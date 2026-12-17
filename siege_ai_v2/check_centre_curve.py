"""Mask teammates in the calibration, then score the path against withheld readings."""
from collections import Counter
import numpy as np
from .check_camera_curve import inputs, rows, LAB, save
from .centre_curve import fit, distance, reader


def audit():
    data,d,blocked,cam,t=inputs()
    read=reader(rows('paired-radar'),t)
    obs=[{p[0]:p[1:] for p in f['team']} for f in data['tracking']['frames']]
    cuts=set(data['motion']['boundaries'])|set(d['cuts'])
    results=[]
    for lo,hi in [(0,len(obs)//2),(len(obs)//2,len(obs))]:
        stats=Counter()
        wrong=[]
        errors=[]
        worst=[]
        for a in range(lo,hi-9,3):
            b=a+9+(a//3)%51
            if b>=hi or any(not d['live'][i] or i in cuts for i in range(a,b+1)):continue
            for k in obs[a].keys() & obs[b].keys():
                if any((i,k) in blocked for i in range(a,b+1)):continue
                q=cam[k]
                if sum(i in q for i in range(a+1,b))<.48*(b-a-1):continue
                left,right=obs[a][k],obs[b][k]
                masked={i:{j:p for j,p in obs[i].items() if j!=k} for i in range(a,b+1)}
                stats['windows']+=1
                w=fit(k,a,b,left,right,q,masked,read)
                if w:
                    stats['accepted']+=1
                    for i,p in w['samples']:
                        if k not in obs[i] or obs[i][k][3]<.75:continue
                        e=distance(p,obs[i][k])
                        errors.append(e)
                        if e>2:worst.append([k,a,b,i,round(e,2)])
                        if any(distance(p,v)<e for v in masked[i].values()):stats['nearer_other']+=1
                for edge,u in ((a,left),(b,right)):
                    for other,v in masked[edge].items():
                        if v[3]<.7 or not 1.8<=distance(v,u)<=6:continue
                        stats['swaps']+=1
                        empty={i:{j:p for j,p in row.items() if j!=other} for i,row in masked.items()}
                        if fit(k,a,b,v if edge==a else left,v if edge==b else right,q,empty,read):
                            wrong.append([k,a,b,other,edge])
        result=dict(counts=stats,compared=len(errors),wrong=wrong,large=worst,
                    errors=np.percentile(errors,[50,95,99,100]).round(3).tolist() if errors else [])
        results.append(result)
        print(stats,len(errors),result['errors'],wrong[:3],worst[:4])
    save(LAB/'centre-mask.json',results)


if __name__=='__main__':audit()

