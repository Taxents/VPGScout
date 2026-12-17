"""Audit joint camera/radar paths on the saved, independently decoded fixture."""
from collections import Counter,defaultdict
from copy import deepcopy
import json
import numpy as np
from .baseline import LAB,save
from .check_interleaved import inputs,measure
from .check_star_identity import page
from .cross_view_motion import project_marks,separate
from .replay_motion import distance
from .joint_paths import solve,extend
from .replay_gaps import audit
from .lineup_report import write_view


def source():
    _,_,raw,tmp=inputs()
    data=page(LAB/'visibility-review.html')
    d=json.loads(next((LAB/'visibility-worker').glob('auto_1658021*/camera-control.json')).read_text())
    tr=data['tracking']
    m=data['motion']
    assert d['match_id']==data['match_id']==1658021 and tr['start']==4970
    for key in ('fills','replacements','marker_conflicts'):m[key]={int(i):p for i,p in m[key].items()}
    blocked={(i,w['symbol']) for w in data.get('disputed_tracks',[]) for i in range(w['first'],w['last']+1)}
    proj,_=project_marks(tr,d,raw)
    return data,d,tmp,separate(tr,proj,blocked),blocked


def masked(data,d,tmp,cam,blocked):
    tr=data['tracking']
    bounds=set(data['motion']['boundaries'])
    paths=defaultdict(dict)
    for i,fr in enumerate(tr['frames']):
        for k,x,y,seg,q in fr['team']:paths[k][i]=(x,y,seg,q)
    groups=defaultdict(list)
    for k,path in paths.items():
        prev=-1
        for t in range(2850,len(tr['frames'])-1):
            if t<=prev or t not in path:continue
            n=(5,9,16,24,36)[(t+k)%5]
            a,b=t,t+n+1
            if b>=len(tr['frames']):continue
            if any(i in bounds or i not in path or path[i][2]!=path[a][2] or path[i][3]<.65 or
                   not d['live'][i] or (i,k) in blocked for i in range(a,b+1)):continue
            prev=b
            for key,left,right in [('two',a,b),('prefix',None,b),('suffix',a,None)]:
                w=solve(k,{i:path[i] for i in (left,right) if i is not None},left,a+1,b-1,right,cam.get(k,{}),tmp)
                groups[key].append([distance(xy,path[i]) for i,xy in w['samples']] if w else [])
    results={}
    for key,values in groups.items():
        errors=[x for r in values for x in r]
        results[key]=dict(attempts=len(values),accepted=sum(bool(r) for r in values),samples=len(errors),
            p95=round(float(np.percentile(errors,95)),3),maximum=round(max(errors),3),
            over_two=sum(max(r,default=0)>2 for r in values))
    return results


def run():
    data,d,tmp,cam,blocked=source()
    tr=data['tracking']
    m=data['motion']
    results=dict(mask=masked(data,d,tmp,cam,blocked),before=measure(data,d,m),controls={})
    print(results['mask'])
    for c,r in [(9,0),(-9,0),(0,18),(0,-18),(0,0)]:
        layer=deepcopy(m)
        shifted={k:{i+c:p for i,p in path.items()} for k,path in cam.items()}
        kept=extend(tr,layer,shifted,tmp[r:]+tmp[:r],d['live'],blocked)
        print(c,r,len(kept),sum(len(w['samples']) for w in kept))
        if c or r:
            results['controls'][str((c,r))]=len(kept)
            assert not kept
    layer['unresolved']=audit(tr,layer,d['live'],blocked,tmp)
    results['after']=measure(data,d,layer)
    results['paths']=kept
    print(results['after']['RCB'],len(layer['unresolved']))
    data['motion']=layer
    write_view(data,LAB/'joint-preview.html')
    save(LAB/'joint-paths.json',results)


if __name__=='__main__':run()
