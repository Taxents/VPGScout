"""Remove short intervals of real readings and challenge the return assignment."""
import sys
from collections import Counter
import numpy as np
from .check_flight_radar import load,rows,LAB,save
from .hud_blackout import camera,window,distance


def masked(tr,d,primary):
    frames=tr['frames']
    cuts=set(d['cuts'])
    fits={}
    results=[]
    for lo,hi in [(0,len(frames)//2),(len(frames)//2,len(frames))]:
        c=Counter()
        errors=[]
        for a in range(lo,hi-8):
            b=a+2+(a%6)
            if any(not d['live'][i] or i in cuts for i in range(a,b+1)):continue
            if min(len(frames[i]['team']) for i in (a,b))<6:continue
            for i in (a,b):
                if i not in fits:fits[i]=camera(tr,d,primary,i)
            if not fits[a] or not fits[b]:continue
            # Only endpoint frames may be read. Interior observations are held out.
            partial=dict(tr,frames={a:frames[a],b:frames[b]})
            c['windows']+=1
            for w in window(partial,d,a,b,fits[a],fits[b],set()):
                k=w['symbol']
                c['paths']+=1
                for i,p in w['samples']:
                    c['samples']+=1
                    seen={v[0]:v[1:] for v in frames[i]['team'] if v[4]>=.75}
                    if k not in seen:continue
                    err=distance(p,seen[k])
                    errors.append(err)
                    if any(distance(p,q)<err for h,q in seen.items() if h!=k):c['closer_to_other']+=1
                    if err>1.5:c['large']+=1
                own=next(v for v in frames[b]['team'] if v[0]==k)
                for other in frames[b]['team']:
                    if other[0]==k or distance(own[1:],other[1:])>6:continue
                    c['wrong_returns']+=1
                    fake=dict(frames[b],team=[v for v in frames[b]['team'] if v[0] not in (k,other[0])]+[[k,*other[1:]]])
                    wrong=dict(tr,frames={a:frames[a],b:fake})
                    if any(x['symbol']==k for x in window(wrong,d,a,b,fits[a],fits[b],set())):
                        c['false_accepts']+=1
        results.append(dict(counts=c,compared=len(errors),
            p50_p95_max=np.percentile(errors,[50,95,100]).round(3).tolist() if errors else []))
    return results


if __name__=='__main__' and '--worker' not in sys.argv:
    data,d=load('flight-final')
    result=masked(data['tracking'],d,rows('paired-radar'))
    print(result)
    save(LAB/'blackout-mask.json',result)

def worker():
    from .check_flight_radar import metrics
    import shutil
    new,d=load('blackout')
    old,previous=load('flight-final')
    assert new['tracking']==old['tracking'] and d==previous
    assert not new['motion']['analysis_eligible']
    assert metrics(new)==metrics(old)
    old_dir,new_dir=[next((LAB/(tag+'-worker')).glob('auto_1658021*')) for tag in ('flight-final','blackout')]
    for file in ('lineup-ball.json','lineup-control.json','lineup-players.json','camera-control.json'):
        assert (old_dir/file).read_bytes()==(new_dir/file).read_bytes(),file
    spans=[s for s in new['motion']['spans'] if s['method']=='camera during radar loss']
    assert len(spans)==4 and all(s['left']==1395 and s['right']==1402 for s in spans)
    print([(s['key'],s['marked']) for s in spans])
    shutil.copyfile(new_dir/'lineup.html',LAB/'blackout-review.html')


if __name__=='__main__' and '--worker' in sys.argv:worker()
