"""Playback only. Follow continuous local peaks during radar contrast loss."""
from collections import Counter,defaultdict
from .replay_motion import distance,between


def signals(rows,live):
    for row,ok in zip(rows,live):
        if not ok:
            yield [],[]
            continue
        own=[]
        red=[]
        for x,y,a,b,_,_,_,_,_,_,db,dg,dr in row.tolist():
            if b>=145 and dr-dg>=10 and dr-db>=7 and b>a:
                red.append((x,y,b))
            elif a>=165 and a>b:
                own.append((x,y,a))
        # A visible set of red markers is still required on every sample.
        if not 5<=len(red)<=13:yield [],[]
        else:yield own if len(own)<=16 else [],red


def candidates(raw,frames,live,cuts):
    from .solo_radar import chains
    from .weak_paths import colours
    labels=colours(raw)
    rows=list(signals(raw,live))
    limits=sorted({0,len(rows)}|set(cuts))
    for side in (0,1):
        bounds={}
        for i,fr in enumerate(frames):
            for x,y,k,q in fr[side]:bounds.setdefault(k,[i,i])[1]=i
        for lo,hi in zip(limits,limits[1:]):
            for path in chains([r[side] for r in rows[lo:hi]]):
                if len(path)<5:continue
                matches={}
                for j,p in path.items():
                    near=[q for q in frames[j+lo][side] if distance(p,q)<2.2]
                    if len(near)==1 and near[0][3] and near[0][:2]==list(p[:2]):
                        matches[j]=near[0][2]
                for j,key in matches.items():
                    if bounds[key][1]!=lo+j or matches.get(j-1)!=key:continue
                    pts=[]
                    for t in range(j+1,j+20):
                        if t not in path:break
                        p=path[t]
                        if t in matches:
                            dst=matches[t]
                            if not pts or bounds[dst][0]!=lo+t or matches.get(t+1)!=dst:break
                            seq=[path[s] for s in range(j-1,t+2)]
                            if any(distance(x,y)>2.1 for x,y in zip(seq,seq[1:])):break
                            if any(distance(between(x[:2],z[:2],.5),y)>1.05 for x,y,z in zip(seq,seq[1:],seq[2:])):break
                            if side==0:
                                votes=Counter(labels[s+lo].get(path[s][:2]) for s in range(j-1,t+2))
                                votes.pop(None,None)
                                if len(votes)>1 or sum(votes.values())<2:break
                            if sum(v[2]>=200 for v in pts)*2<len(pts):break
                            yield dict(side=side,src=key,dst=dst,end=j+lo,start=t+lo,
                                       points=[list(v[:2]) for v in pts])
                            break
                        group=frames[t+lo][side]
                        if len(group)>=11 or any(distance(p,q)<2 for q in group):break
                        if any(distance(p,q)<1.2 for q in frames[t+lo][1-side]):break
                        pts.append(p)


def recover(rows,frames,live,cuts):
    if not len(rows)==len(frames)==len(live):raise ValueError('Different signal timelines')
    options=list(candidates(rows,frames,live,cuts))
    left=Counter((p['side'],p['src']) for p in options)
    right=Counter((p['side'],p['dst']) for p in options)
    occupied=defaultdict(list)
    result=[]
    for p in sorted(options,key=lambda p:len(p['points'])):
        s=p['side']
        if left[s,p['src']]!=1 or right[s,p['dst']]!=1:continue
        proposed=list(enumerate(p['points'],p['end']+1))
        if any(len(frames[i][s])+len(occupied[i,s])>=11 or
               any(distance(q,v)<2 for q in occupied[i,s]+occupied[i,1-s]) for i,v in proposed):continue
        for i,v in proposed:occupied[i,s].append(v)
        result.append(p)
    return sorted(result,key=lambda p:p['end'])

