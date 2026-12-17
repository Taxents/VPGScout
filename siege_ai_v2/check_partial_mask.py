"""Mask the middle of known trajectories and substitute nearby teammate endpoints."""
from .check_camera_curve import inputs,rows,LAB,save
from .partial_joint import supported_end,solve,reader,distance,aligned
from .marker_witness import timing
from collections import Counter
import numpy as np


def audit(edge=False):
    from .radar_edge import follow
    data,d,blocked,cam,t=inputs()
    tr=data['tracking']
    read=reader(rows('paired-radar'),t)
    scores=timing(tr,[v[:,:8] for v in t[1::2]])
    obs=[{p[0]:p[1:] for p in f['team']} for f in tr['frames']]
    cuts=set(data['motion']['boundaries'])|set(d['cuts'])
    results=[]
    for lo,hi in [(0,len(obs)//2),(len(obs)//2,len(obs))]:
        counts=Counter()
        wrong=[]
        errors=[]
        large=[]
        for a in range(lo,hi-20,5):
            b=a+20
            if any(not d['live'][i] or i in cuts for i in range(a,b+1)):continue
            for k in obs[a].keys() & obs[b].keys():
                if any((i,k) in blocked for i in range(a,b+1)):continue
                if not edge and sum(i in cam[k] for i in range(a+1,b))<3:continue
                for fixed,far in [(b,a),(a,b)]:
                    def fit(other):
                        path={far:obs[far][k],fixed:obs[fixed][other]}
                        if edge:
                            occ=obs if k==other else {i:{j:p for j,p in obs[i].items() if j!=other} for i in range(a,b+1)}
                            w=follow(k,fixed,far,{fixed:path[fixed]},occ,read,cam[k])
                            if w and aligned(scores,w['left'],w['right']):return w
                            return
                        w=solve(k,path,a if fixed==a else None,a+1,b-1,b if fixed==b else None,cam[k],t)
                        if not w or not aligned(scores,w['left'],w['right']):return
                        occ={i:{j:p for j,p in obs[i].items() if j not in (k,other)} for i in range(a,b+1)}
                        if supported_end(w,path,far,occ,read,cam[k]):return w
                    counts['tried']+=1
                    w=fit(k)
                    if w:
                        counts['kept']+=1
                        for i,pt in w['samples']:
                            if k not in obs[i] or obs[i][k][3]<.75:continue
                            error=distance(pt,obs[i][k])
                            errors.append(error)
                            if error>2:large.append([k,fixed,i,pt,obs[i][k],round(error,3)])
                    for other,v in obs[fixed].items():
                        if v[3]<.75 or not 1.8<=distance(v,obs[fixed][k])<=6:continue
                        counts['swaps']+=1
                        if fit(other):wrong.append([k,a,b,other,fixed])
        result=dict(counts=counts,compared=len(errors),wrong=wrong,large=large,
                    errors=np.percentile(errors,[50,95,99,100]).round(3).tolist() if errors else [])
        results.append(result)
        print(counts,len(errors),result['errors'],wrong[:5],flush=True)
    save(LAB/('edge-mask.json' if edge else 'partial-mask.json'),results)

if __name__=='__main__':
    import sys
    audit('--edge' in sys.argv)
