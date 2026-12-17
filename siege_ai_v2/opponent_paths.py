"""Anonymous display-only continuity from independently observed opposing paths."""
from collections import defaultdict,Counter
from math import dist
from .solo_radar import chains
from .replay_motion import distance,between
from .pair_shapes import supported


def candidates(frames,side,start,other,alignment,shift,cuts):
    """Both ends must be attached to a continuous track on the other broadcast."""
    matched=alignment['rows']
    rows=[]
    pairs=[]
    for j,(row,groups) in enumerate(zip(other,matched,strict=True)):
        pts=[(int(r[0])+shift[0],int(r[1])+shift[1],int(r[3-side])) for r in row if r[3-side]>=160]
        rows.append(pts if 3<=len(pts)<=13 and min(map(len,groups))>=1 else [])
        pairs.append({tuple(p[2:]):tuple(p[:2]) for p in groups[side]})
    for path in chains(rows):
        last=None
        anchors={}
        for t,p in path.items():
            i=start+t
            point=pairs[t].get(p[:2])
            if not point:continue
            hit=[q for q in frames[i][side] if q[3] and tuple(q[:2])==point]
            if len(hit)!=1:continue
            anchors[t]=hit[0]
        for j,b in anchors.items():
            k=last
            last=j
            if k is None or not 2<=j-k<=19 or k-1 not in anchors or j+1 not in anchors:continue
            a=anchors[k]
            if a[2]==b[2] or anchors[k-1][2]!=a[2] or anchors[j+1][2]!=b[2]:continue
            if any(start+t in cuts for t in range(k,j+2)):continue
            if any(sum(distance(q,frames[start+t][side][z])<3 for z in range(len(frames[start+t][side])))!=1
                   for t,q in ((k,a),(j,b))):continue
            if any(min(map(len,matched[t]))<2 for t in (k,j)):continue
            if any(sum(dist(q[:2],path[t][:2])<4 for q in rows[t])!=1 for t in range(k,j+1)):continue
            if any(any(q[2] in (a[2],b[2]) for q in frames[start+t][side]) for t in range(k+1,j)):continue
            offsets=[[v-u for u,v in zip(path[t][:2],q[:2])] for t,q in ((k,a),(j,b))]
            if dist(*offsets)>2:continue
            pts=[a[:2]]
            for t in range(k+1,j):
                delta=between(*offsets,(t-k)/(j-k))
                xy=[round(v+d,3) for v,d in zip(path[t],delta)]
                group=frames[start+t][side]
                if not (12<=xy[0]<=211 and 8<=xy[1]<=121):break
                if len(group)>=11 or any(distance(q,xy)<2.4 for q in group):break
                if distance(pts[-1],xy)>2.6:break
                pts.append(xy)
            if len(pts)!=j-k or distance(pts[-1],b)>2.6:continue
            pts.append(b[:2])
            if any(distance(between(u,w,.5),v)>1.05 for u,v,w in zip(pts,pts[1:],pts[2:])):continue
            yield dict(side=side,start=start+k,end=start+j,left=a[2],right=b[2],points=pts[1:-1])


def recover(frames,sections,cuts):
    by_end=defaultdict(list)
    by_start=defaultdict(list)
    proposals=[]
    cuts=set(cuts)
    for start,other,alignment,shift in sections:
        if start<0 or start+len(other)>len(frames):raise ValueError('Different timeline')
        if not supported(alignment):continue
        for side in (0,1):
            for p in candidates(frames,side,start,other,alignment,shift,cuts):
                by_start[side,p['left']].append(p)
                by_end[side,p['right']].append(p)
                proposals.append(p)
    taken=defaultdict(list)
    accepted=[]
    for p in sorted(proposals,key=lambda x:len(x['points'])):
        side=p['side']
        if len(by_start[side,p['left']])!=1 or len(by_end[side,p['right']])!=1:continue
        steps=list(enumerate(p['points'],p['start']+1))
        if any(len(frames[i][side])+len(taken[side,i])>=11 or
               any(distance(q,xy)<2.4 for q in taken[side,i]) for i,xy in steps):continue
        for i,xy in steps:taken[side,i].append(xy)
        accepted.append(p)
    return accepted
