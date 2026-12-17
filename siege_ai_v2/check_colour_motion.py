"""Remove observed positions before interpolation, then score against the withheld radar."""
import json
from collections import Counter
import numpy as np
from .baseline import LAB,save
from .replay_motion import build,distance,tracks


def evaluate(data,d):
    tr=data['tracking']
    frames=tr['frames']
    strong=tracks(tr,'team')
    paths=tracks(tr,'team',.58)
    results={}
    for gap in (1,2,3):
        errors=[]
        accepted=attempts=0
        # Separate windows by at least two flanks on each side. Hide just one
        # player per frame so other players remain obstacles for the estimate.
        for phase in range(10):
            masked=list(frames)
            targets={}
            for i in range(phase+2,len(frames)-gap-3,10):
                j=i+gap+1
                for k,seg in paths:
                    path=paths[k,seg]
                    firm=strong.get((k,seg),{})
                    if i not in path or j not in path or (i in firm and j in firm):continue
                    if any(t not in firm for t in range(i+1,j)):continue
                    if not all(d['live'][t] for t in range(i,j+1)):continue
                    for t in range(i+1,j):
                        masked[t]=dict(frames[t],team=[p for p in frames[t]['team'] if p[0]!=k])
                    targets[i,j,k,seg]=firm
                    break
            attempts+=len(targets)
            m=build(dict(data,tracking=dict(tr,frames=masked)),d)
            for s in m['spans']:
                if s['method']!='motion-supported colour':continue
                a,b=s['left'],s['right']
                k,seg=s['key']
                truth=targets.get((a,b,k,seg))
                if not truth:continue
                accepted+=1
                for t in range(a+1,b):
                    pred,=[p[1:3] for p in m['fills'][t]['team'] if p[0]==k and p[3]==seg]
                    errors.append(distance(pred,truth[t]))
        if errors:
            results[gap]=dict(trials=attempts,accepted=accepted,samples=len(errors),
                median_m=round(float(np.median(errors)),3),p95_m=round(float(np.percentile(errors,95)),3),
                max_m=round(max(errors),3))
    return results


def run():
    data=json.JSONDecoder().raw_decode((LAB/'player-log.html').read_text(encoding='utf8').split('const data=')[1])[0]
    root=LAB/'radar-worker'/json.loads((LAB/'radar-worker.json').read_text())['run_id']
    d=json.loads((root/'camera-control.json').read_text())
    m=build(data,d)
    gains=Counter(s['right']-s['left']-1 for s in m['spans'] if s['method']=='motion-supported colour')
    results=evaluate(data,d)
    assert len(results)==3 and all(r['p95_m']<1.5 for r in results.values())
    report=dict(match=data['match_id'],added_windows=gains,masked=results,
                reference='Withheld high-confidence radar on the same match. No identity validation.')
    save(LAB/'colour-motion.json',report)
    print(report)


if __name__=='__main__':run()
