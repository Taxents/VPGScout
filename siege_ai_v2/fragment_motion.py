"""Short anonymous replay gaps. Require a unique continuation across both flanks."""
from collections import Counter,defaultdict
from .replay_motion import distance,between,curve
from .bridge_competition import wins
from .weak_paths import colours,conflict,weak_points,contradicted


def propose(solo,side,raw,live,cuts):
    frames=solo['frames']
    paths=defaultdict(dict)
    used=set()
    busy=defaultdict(list)
    for w in solo.get('contrast',()):
        if w['side']!=side:continue
        used.update(((w['src'],1),(w['dst'],-1)))
        for i,p in enumerate(w['points'],w['end']+1):busy[i].append(p)
    for i,fr in enumerate(frames):
        for x,y,key,q in fr[side]:paths[key][i]=(x,y,q)
    labels=colours(raw) if side==0 else None
    peaks=weak_points(raw,side)
    start=defaultdict(list)
    finish=defaultdict(list)
    seen=defaultdict(list)
    for k,path in paths.items():
        start[min(path)].append(k)
        finish[max(path)].append(k)
        for t in path:seen[t].append(path)
    for k,left in paths.items():
        i=max(left)
        if (k,1) in used:continue
        if not all(t in left and left[t][2]>=145 for t in range(i-2,i+1)):continue
        for j in range(i+2,min(len(frames)-2,i+11)):
            if not start[j] or any(t in cuts or not live[t] for t in range(i-2,j+3)):continue
            for key in start[j]:
                if (key,-1) in used:continue
                right=paths[key]
                if not all(t in right and right[t][2]>=145 for t in range(j,j+3)):continue
                if distance(left[i],right[j])>2.05*(j-i):continue
                if any(sum(distance(g,p)<3 for g in frames[t][side])!=1 for t,p in ((i,left[i]),(j,right[j]))):continue
                # Other players may disappear or emerge a few frames earlier.
                # Compare endpoints across time, even if they fail our straight-run test.
                def competes(t,sign,path,table,chosen):
                    for dt in range(1,11):
                        u=t+sign*dt
                        for idx in table.get(u,()):
                            if idx==chosen:continue
                            p=paths[idx][u]
                            if distance(path[t],p)>1.1+2*dt:continue
                            expected=between(path[t][:2],path[t-2*sign][:2],-dt/2)
                            if distance(expected,p)<1.5+1.15*dt:return True
                    return False
                competition=competes(i,1,left,start,key) or competes(j,-1,right,finish,k)
                if competition:
                    if j-i>4:continue
                    # A second fragment can return almost on top of the original
                    # position even when the first plausible exit was farther away.
                    def near_exit(t,sign,table,chosen,point):
                        return any(idx!=chosen and distance(point,paths[idx][u])<(5 if j-i==4 else 3.5)
                                   for u in range(t+sign,t+11*sign,sign) for idx in table.get(u,()))
                    if (near_exit(i,1,start,key,right[j]) or near_exit(j,-1,finish,k,left[i]) or
                            near_exit(i,1,start,key,left[i]) or near_exit(j,-1,finish,k,right[j])):continue
                if conflict(labels,left,right,i,j) or not wins(left,right,i,j,seen[i],seen[j],1.2):continue
                mid=between(left[i][:2],right[j][:2],.5)
                if any(distance(mid,between(path[t][:2],path[t+step][:2],-(j-i)/4))>(1.2 if competition else 2.1)
                       for path,t,step in ((left,i,-2),(right,j,2))):continue
                points={t:between(left[i][:2],right[j][:2],(t-i)/(j-i)) for t in range(i+1,j)}
                if j-i>4:
                    edges={t:path[t][:2] for path,ts in ((left,range(i-2,i+1)),(right,range(j,j+3))) for t in ts}
                    turns={t:curve(edges,i,j,t) for t in points}
                    if any(distance(p,turns[t])>1.1 for t,p in points.items()):continue
                    points={t:between(p,turns[t],.5) for t,p in points.items()}
                if j-i>7 and sum(any(distance(p,q)<1.35 for q in peaks[t]) for t,p in points.items())<2:continue
                if contradicted(peaks,points):continue
                if any(len(frames[t][side])+len(busy[t])>=11 or
                       any(distance(p,q)<2.4 for q in frames[t][side]+busy[t]) for t,p in points.items()):continue
                yield dict(src=k,dst=key,side=side,end=i,start=j,points=list(points.values()),method='motion')


def join(solo,raw,live,cuts):
    if not len(raw)==len(live)==len(solo['frames']):raise ValueError('Different source lengths')
    candidates=[w for k in range(2) for w in propose(solo,k,raw,live,cuts)]
    left=Counter((w['side'],w['src']) for w in candidates)
    right=Counter((w['side'],w['dst']) for w in candidates)
    pending=defaultdict(list)
    for w in candidates:
        for i,p in enumerate(w['points'],w['end']+1):pending[i,w['side']].append(p)
    extra=Counter((i,w['side']) for w in solo.get('contrast',()) for i in range(w['end']+1,w['start']))
    keep=[]
    for w in candidates:
        k=w['side']
        if left[k,w['src']]!=1 or right[k,w['dst']]!=1:continue
        if any(len(pending[i,k])+len(solo['frames'][i][k])+extra[i,k]>11 or
               any(p is not q and distance(p,q)<2.4 for q in pending[i,k])
               for i,p in enumerate(w['points'],w['end']+1)):continue
        keep.append(w)
    return keep

