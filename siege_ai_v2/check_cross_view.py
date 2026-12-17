"""Cross-channel recovery test on later source samples and genuine gaps."""
from collections import Counter,defaultdict
import json
import numpy as np
from .baseline import LAB,save
from .check_trajectory import sources,measure
from .desktop_motion import paired_playback
from .cross_view_motion import project_marks,separate,bridge,candidates
from .replay_motion import build,distance,between
from .trajectory import merge
from .lineup_report import write_view


def stats(errors):
    if not errors:return dict(n=0)
    return dict(n=len(errors),median=round(float(np.median(errors)),3),
                p95=round(float(np.percentile(errors,95)),3),over2=sum(e>2 for e in errors),
                maximum=round(max(errors),3))


def assess(tr,d,projections,blocked,stop):
    # The target's own HUD samples inside the gap cannot contribute to its projection.
    paths=defaultdict(dict)
    cuts=set(d['cuts'])
    for i,frame in enumerate(tr['frames']):
        if i<stop or not d['live'][i]:continue
        for p in frame['team']:
            if p[4]>=.82 and (i,p[0]) not in blocked:paths[p[0],p[3]][i]=p
    scores={}
    for length in (3,6,12,24,36,48):
        errs=[]
        linear=[]
        attempts=accepted=0
        by_role=defaultdict(list)
        worst=[]
        for (k,seg),track in paths.items():
            previous=-1
            for i,left in track.items():
                j=i+length+1
                if i<previous or j not in track:continue
                if any(t in cuts or not d['live'][t] or (t,k) in blocked for t in range(i+1,j+1)):continue
                targets=[t for t in range(i+1,j) if t in track]
                if len(targets)<.55*length:continue
                previous=j
                attempts+=1
                result=bridge(i,j,left,track[j],projections.get(k,{}))
                if not result:continue
                accepted+=1
                samples=dict(result[0])
                for t in targets:
                    err=distance(samples[t],track[t][1:3])
                    errs.append(err)
                    by_role[k].append(err)
                    worst.append((round(err,2),t,k))
                    linear.append(distance(between(left[1:3],track[j][1:3],(t-i)/(j-i)),track[t][1:3]))
        scores[length]=dict(attempts=attempts,accepted=accepted,errors=stats(errs),linear=stats(linear),
                           by_symbol={k:stats(e) for k,e in by_role.items()},worst=sorted(worst,reverse=True)[:5])
        print(length,attempts,accepted,stats(errs),stats(linear),flush=True)
    return scores


def run():
    data,d,obs=sources()
    rows=obs[::2]
    tr=data['tracking']
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    data['motion']=build(data,d)
    m=paired_playback(data,d['live'],rows)
    original=json.dumps([tr,data['player_log'],data['control']],sort_keys=True)
    before=measure(data,d,m)
    from .cross_view_motion import body_links
    body_paths={}
    projections,counts=project_marks(tr,d,rows,body_paths=body_paths)
    marks=separate(tr,projections,blocked)
    clean=body_links(tr,d,marks,body_paths,blocked)
    counts['unmarked']=sum(map(len,clean.values()))-sum(map(len,marks.values()))
    # Rebuild every role with its entire raw HUD track removed. This also excludes
    # indirect effects through rival body proposals and teammate pan checks.
    hidden={}
    for k in sorted(clean):
        masked=dict(tr,frames=[dict(team=[p for p in f['team'] if p[0]!=k]) for f in tr['frames']])
        body={}
        other,_=project_marks(masked,d,rows,body_paths=body)
        masked_paths=body_links(masked,d,separate(masked,other,blocked),body,blocked)
        hidden[k]=masked_paths.get(k,{})
        print('Withheld',k,len(hidden[k]),flush=True)
    held=assess(tr,d,hidden,blocked,2889)
    offered=candidates(tr,d,m,clean,blocked)
    kept=merge(tr,m,offered)
    after=measure(data,d,m)
    assert original==json.dumps([tr,data['player_log'],data['control']],sort_keys=True)
    print(counts,len(offered),len(kept),sum(len(w['samples']) for w in kept),sum(map(Counter,after.values()),Counter()))
    write_view(data,LAB/'cross-view.html')
    save(LAB/'cross-view.json',dict(before=before,after=after,held=held,counts=counts,windows=kept,
            source=data['vod'],offset=d['offset'],scope='anonymous opponent fit, replay only'))


if __name__=='__main__':run()
