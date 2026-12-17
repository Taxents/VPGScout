"""Mask real second-half positions and try incorrect exits at nearby crossings."""
from collections import Counter,defaultdict
import numpy as np
from .short_motion import proposal,distance
from .check_interleaved import inputs,LAB,save


def trial(data,d,temporal,cam=None,first=False):
    cam=cam or {}
    tr=data['tracking']
    cuts=set(d['cuts'])
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    for i,fr in enumerate(tr['frames']):
        for k,x,y,seg,q in fr['team']:
            paths[k][i]=occupied[i][k]=(x,y,seg,q)
    stats=Counter()
    errors=[]
    rival_errors=[]
    half=len(tr['frames'])//2
    for a in range(6 if first else half,half-12 if first else len(tr['frames'])-12,3):
        b=a+2+(a//3)%6
        if any(not d['live'][i] or i in cuts for i in range(a-4,b+5)):continue
        for k,p in paths.items():
            if any(i not in p or p[i][3]<.65 or p[i][2]!=p[a][2] for i in range(a,b+1)):continue
            masked={i:{j:v for j,v in occupied[i].items() if j!=k} for i in range(a,b+1)}
            anchors={i:p[i] for i in range(a-4,b+5) if i in p and not a<i<b}
            stats['tested']+=1
            near=any(distance(p[i],q)<4 for i in range(a,b+1) for q in masked[i].values())
            if near:stats['near']+=1
            w=proposal(k,a,b,anchors,masked,cam.get(k,{}),temporal)
            if w:
                stats['accepted']+=1
                if near:stats['near_accepted']+=1
                for i,xy in w['samples']:
                    e=distance(xy,p[i])
                    errors.append(e)
                    if any(distance(xy,q)<e for q in masked[i].values()):stats['closer_to_other']+=1
            for alt,q in masked[b].items():
                if distance(q,p[b])>6 or q[3]<.7:continue
                if any(i not in paths[alt] or paths[alt][i][2]!=q[2] for i in range(b,b+5)):continue
                # Simulate the worst case, with a colour misread and the rival
                # missing for the duration. Only motion can reject this exit.
                wrong={i:v for i,v in anchors.items() if i<=a}
                for i in range(b,b+5):
                    x,y,_,s=paths[alt][i]
                    wrong[i]=(x,y,p[a][2],s)
                empty={i:{j:v for j,v in row.items() if j!=alt} for i,row in masked.items()}
                stats['false_exits']+=1
                result=proposal(k,a,b,wrong,empty,cam.get(k,{}),temporal)
                if result:
                    stats['false_accepted']+=1
                    rival_errors.append([k,a,b,alt,round(distance(q,p[b]),2)])
    result=dict(stats=stats,metres=np.percentile(errors,[50,95,99,100]).round(3).tolist(),
        samples=len(errors),over_two=sum(e>2 for e in errors),false_accepts=rival_errors)
    print(stats,result['metres'],len(errors),result['over_two'],rival_errors[:8])
    return result


if __name__=='__main__':
    from .cross_view_motion import project_marks,separate
    data,d,raw,temporal=inputs()
    tr=data['tracking']
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    cam=separate(tr,project_marks(tr,d,raw)[0],blocked)
    save(LAB/'short-mask.json',dict(motion_only=trial(data,d,None),with_reader=trial(data,d,temporal),both=trial(data,d,temporal,cam)))
    from .check_red_layout import setup,ROOT,page,json
    sym,_=setup()
    red=page(ROOT/'decimal/motion.html')
    detail=json.loads((ROOT/'decimal/detail.json').read_text())
    save(LAB/'short-holdout.json',dict(first=trial(data,d,temporal,cam,True),
        red=trial(red,detail,sym['interleaved']),red_first=trial(red,detail,sym['interleaved'],first=True)))
