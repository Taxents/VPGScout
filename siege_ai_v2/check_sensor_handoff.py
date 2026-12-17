"""Mask the named track, including camera and HUD outages at opposite ends."""
from collections import defaultdict
import json
import numpy as np
from .baseline import LAB,save
from .check_interleaved import inputs
from .check_star_identity import page
from .sensor_handoff import handoff,distance
from .cross_view_motion import project_marks,separate


def trial():
    folder=next((LAB/'disc-worker').glob('auto_1658021*'))
    previous=page(folder/'lineup.html')
    _,_,primary,temporal=inputs()
    detail=json.loads((folder/'camera-control.json').read_text())
    tr=previous['tracking']
    m=previous['motion']
    live=detail['live']
    blocked={(i,p['symbol']) for p in previous['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    cuts=set(m['boundaries'])
    cam=separate(tr,project_marks(tr,detail,primary)[0],blocked)
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        for k,x,y,seg,q in f['team']:
            paths[k][i]=occupied[i][k]=(x,y,seg,q)
    output={}
    for width in (12,18,30,38):
        errors=[]
        attempts=accepted=0
        worst=None
        for k,path in paths.items():
            for a in range(2850,len(live)-width-1,width//2):
                b=a+width
                if any(i in cuts or not live[i] or (i,k) in blocked for i in range(a,b+1)):continue
                if a not in path or b not in path:continue
                truth={i:path[i] for i in range(a+1,b) if i in path and path[i][3]>=.85}
                if len(truth)<(b-a-1)*.5:continue
                mask={i:{j:p for j,p in occupied[i].items() if j!=k} for i in range(a+1,b)}
                for direction in (1,-1):
                    mid=(a+b)//2
                    partial={i:cam[k][i] for i in range(a+1,b) if (i-mid)*direction<=1 and i in cam[k]}
                    if len(partial)<3:continue
                    rows={2*i+1:temporal[2*i+1] if (i-mid)*direction>=-1 else temporal[2*i+1][:0]
                          for i in range(a+1,b)}
                    attempts+=1
                    result=handoff(k,a,b,{a:path[a],b:path[b]},mask,rows,partial)
                    if not result:continue
                    accepted+=1
                    for i,p in result['samples']:
                        if i not in truth:continue
                        delta=distance(p,truth[i])
                        if worst is None or delta>worst[0]:worst=[delta,k,a,b,i,direction]
                        errors.append(delta)
        output[width]=dict(attempts=attempts,accepted=accepted,samples=len(errors),
            p95=float(np.percentile(errors,95)) if errors else None,over_two=sum(x>2 for x in errors),worst=worst)
        print(width,output[width])
    save(LAB/'handoff-controls.json',output)


if __name__=='__main__':trial()
