"""Extend a measured anonymous path into a fade using a second reader."""
from collections import Counter,defaultdict
from math import dist
from .replay_motion import distance,between


def paths(extra,frames,cuts):
    from .solo_radar import chains
    rows=[]
    for i,points in enumerate(extra):
        group=[(x,y,q) for x,y,q,*_ in points.tolist() if q>=155]
        rows.append(group if len(group)<=14 and len(frames[i][1])>=6 else [])
    limits=sorted({0,len(rows)}|set(cuts))
    for lo,hi in zip(limits,limits[1:]):
        for path in chains(rows[lo:hi]):
            if len(path)>=4:yield {lo+t:p for t,p in path.items()}


def proposals(raw,extra,frames,cuts):
    bounds={}
    for i,(group,_) in enumerate(frames):
        for _,_,k,_ in group:bounds.setdefault(k,[i,i])[1]=i
    weak=[[(x,y) for x,y,q,*_ in row.tolist() if q>=55] for row in raw]
    for path in paths(extra,frames,cuts):
        anchors={}
        for i,p in path.items():
            near=[q for q in frames[i][0] if distance(p,q)<2.7]
            if len(near)==1 and near[0][3] and dist(p[:2],near[0][:2])<=1.5:anchors[i]=near[0]
        for i,a in anchors.items():
            key=a[2]
            for step in (1,-1):
                if bounds[key][int(step>0)]!=i:continue
                b=anchors.get(i-step)
                if not b or b[2]!=key:continue
                prev=[b,a]
                pts={}
                hits=0
                for gap in range(1,10):
                    t=i+gap*step
                    if t not in path:break
                    pos=path[t]
                    if pos[2]<175:break
                    group,opp=frames[t]
                    if len(group)>=11 or any(distance(q,pos)<2.4 for q in group):break
                    if any(distance(q,pos)<1.5 for q in opp):break
                    if distance(prev[-1],pos)>2.55:break
                    if distance(between(prev[-2][:2],pos[:2],.5),prev[-1])>1.05:break
                    hits+=any(dist(pos[:2],q)<=2 for q in weak[t])
                    pts[t]=[pos[0],pos[1],key,0]
                    prev.append(pos)
                if not pts:continue
                if not hits and len(pts)<3:continue
                yield (key,step,pts,hits)


def extend(raw,extra,frames,cuts):
    if not len(raw)==len(extra)==len(frames):raise ValueError('Different radar timelines')
    options=list(proposals(raw,extra,frames,cuts))
    counts=Counter((k,step) for k,step,pts,hits in options)
    added=defaultdict(list)
    for k,step,pts,hits in sorted(options,key=lambda item:(-item[3],-len(item[2]))):
        if counts[k,step]!=1:continue
        if any(len(frames[i][0])+len(added[i])>=11 or any(distance(q,p)<2.4 for q in added[i])
               for i,p in pts.items()):continue
        for i,p in pts.items():added[i].append(p)
    for i,group in added.items():frames[i][0].extend(group)
    return sum(map(len,added.values()))
