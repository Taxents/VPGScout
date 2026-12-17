"""Mask named positions and test blind motion association on numeric HUD samples."""
from collections import defaultdict,Counter
import json
import numpy as np
from .baseline import LAB,save
from .check_interleaved import inputs
from .check_star_identity import page
from .disc_paths import bridge,reader,recover,distance
from .cross_view_motion import project_marks,separate
from .desktop_motion import export


def trial():
    folder=next((LAB/'excursion-worker').glob('auto_1658021*'))
    previous=page(folder/'lineup.html')
    _,_,primary,temporal=inputs()
    detail=json.loads((folder/'camera-control.json').read_text())
    tr=previous['tracking']
    m=previous['motion']
    live=detail['live']
    blocked={(i,p['symbol']) for p in previous['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    for field in ('fills','replacements','marker_conflicts','ball_conflicts'):
        m[field]={int(i):p for i,p in m[field].items()}
    cuts=set(m['boundaries'])
    cam=separate(tr,project_marks(tr,detail,primary)[0],blocked)
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        for k,x,y,seg,q in f['team']:
            paths[k][i]=occupied[i][k]=(x,y,seg,q)
    read=reader(primary,temporal)
    out={}
    for width in (6,12,24,36):
        errors=[]
        attempts=accepted=0
        worst=None
        for k,path in paths.items():
            for a in range(2850,len(live)-width-1,width+2):
                b=a+width
                if any(i in cuts or not live[i] or (i,k) in blocked for i in range(a-1,b+2)):continue
                if not all(i in path for i in (a-1,a,b,b+1)):continue
                truth={i:path[i] for i in range(a+1,b) if i in path and path[i][3]>=.85}
                if len(truth)<(b-a-1)*.5:continue
                attempts+=1
                mask={i:{j:p for j,p in occupied[i].items() if j!=k} for i in range(a+1,b)}
                anchors={i:path[i] for i in (a-1,a,b,b+1)}
                result=bridge(k,a,b,anchors,mask,read,{})
                if not result:continue
                accepted+=1
                for i,xy in result['samples']:
                    if i not in truth:continue
                    delta=distance(xy,truth[i])
                    if worst is None or delta>highest:
                        highest=delta
                        worst=(k,a,b,i,xy,truth[i])
                    errors.append(delta)
        out[width]=dict(attempts=attempts,accepted=accepted,samples=len(errors),
            p95=float(np.percentile(errors,95)) if errors else None,maximum=max(errors,default=None),
            over_two=sum(x>2 for x in errors),worst=worst)
        print(width,out[width],flush=True)
    offsets={}
    for a,b in [(18,0),(-18,0),(0,18),(0,-18),(0,0)]:
        from copy import deepcopy
        layer=deepcopy(m)
        kept=recover(tr,layer,primary[a:]+primary[:a],temporal[b:]+temporal[:b],live,blocked,cam)
        offsets[str((a,b))]=[len(kept),sum(len(w['samples']) for w in kept)]
    print(offsets)
    cache=export(folder/'match_analysis.json',previous,layer)
    spans=[s for s in layer['spans'] if s['method'] in ('disc motion','sensor handoff')]
    import math
    from .radar_world import meters
    rotated=set(json.loads((folder/'match_analysis.json').read_text())['rotated_frames'])
    samples=[(w['symbol'],w['left'],w['right'],len(s.get('camera_match',[])),
              any(t['start']<=w['left'] and t['start']+len(t['points'])>w['right'] and
                  all(math.dist(t['points'][i-t['start']],meters(*p,i in rotated))<.002 for i,p in w['samples'])
                  for t in cache['spans']))
             for w,s in zip(kept,spans,strict=True)]
    print(samples)
    save(LAB/'disc-path-controls.json',dict(hidden=out,offsets=offsets,windows=samples))


if __name__=='__main__':trial()
