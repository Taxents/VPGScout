"""Second pass over unclaimed short gaps, using the original low-score radar peaks."""
from collections import defaultdict,Counter
from .replay_motion import distance,between,curve
from .bridge_competition import wins


def colours(records):
    return [{(p[0],p[1]):p[6] for p in row.tolist() if p[7]>=190 and p[2]>=190} for row in records]


def conflict(labels,a,b,i,j):
    if not labels:return False
    def flank(path,t,step):
        votes=Counter(labels[k].get(path[k][:2]) for k in (t,t+step,t+step*2))
        return next((k for k,n in votes.items() if k and n>=2),None)
    x,y=flank(a,i,-1),flank(b,j,1)
    return bool(x and y and x!=y)


def weak_points(records,side):
    return [[(x,y,q) for x,y,a,b,_,_,_,_,_,_,db,dg,dr in row.tolist()
             if (q:=(b if side else a))>=60 and
             (not side or dr-dg>=12 and dr-db>=9)] for row in records]


def contradicted(peaks,proposal):
    """Two nearby observations displaced to the same side challenge a straight line."""
    if not peaks or len(proposal)<2:return False
    last=None
    for t,pos in proposal.items():
        nearby=[p for p in peaks[t] if distance(pos,p)<=3]
        if len(nearby)!=1 or distance(pos,nearby[0])<=1.3:
            last=None
            continue
        vector=(nearby[0][0]-pos[0],nearby[0][1]-pos[1])
        if last and distance(last,vector)<1.5:return True
        last=vector
    return False


def join(peaks,rows,paths,cuts,links,gaps,labels):
    present=defaultdict(list)
    starts=defaultdict(list)
    for k,path in enumerate(paths):
        if k not in gaps:starts[min(path)].append(k)
        for t in path:present[t].append(path)
    options=[]
    for src,a in enumerate(paths):
        if src in links:continue
        i=max(a)
        for j in range(i+2,min(len(rows),i+14)):
            if j in cuts or j-1 in cuts:break
            for dst in starts[j]:
                b=paths[dst]
                if distance(a[i],b[j])>1.1+2*(j-i):continue
                if any(sum(distance(path[t],p)<3 for p in rows[t])!=1 for path,t in ((a,i),(b,j))):continue
                if conflict(labels,a,b,i,j):continue
                if not wins(a,b,i,j,present[i],present[j]):continue
                track={t:(a if t<=i else b)[t][:2] for t in (i-2,i-1,i,j,j+1,j+2)}
                proposal={}
                hits=[]
                for t in range(i+1,j):
                    line=between(track[i],track[j],(t-i)/(j-i))
                    pos=curve(track,i,j,t)
                    if distance(pos,line)>2:break
                    nearby=[p for p in peaks[t] if distance(p,pos)<=1.8]
                    if len(nearby)>1:break
                    if nearby:
                        p=nearby[0]
                        if distance(pos,p)>1.3:break
                        pos=between(pos,p[:2],.75)
                        hits.append(t)
                    if len(rows[t])>=11 or any(distance(p,pos)<2.1 for p in rows[t]):break
                    proposal[t]=(*pos,0)
                if len(proposal)!=j-i-1 or len(hits)<.65*len(proposal):continue
                if max(v-u for u,v in zip([i]+hits,hits+[j]))>3:continue
                pts=[a[i-1],a[i],*proposal.values(),b[j],b[j+1]]
                if any(distance(v,w)>2.6 for v,w in zip(pts,pts[1:])):continue
                if any(distance(between(u[:2],w[:2],.5),v)>1.05 for u,v,w in zip(pts,pts[1:],pts[2:])):continue
                options.append((src,dst,proposal,hits))
    left=Counter(p[0] for p in options)
    right=Counter(p[1] for p in options)
    added=[]
    for src,dst,proposal,hits in options:
        if left[src]!=1 or right[dst]!=1:continue
        if any(len(rows[t])>=11 or any(distance(p,pos)<2.1 for p in rows[t]) for t,pos in proposal.items()):continue
        for t,p in proposal.items():rows[t].append(p)
        links[src]=dst
        gaps[dst]=proposal
        added.append((src,dst,proposal,hits))
    return added

def corroborate(peaks,extra):
    """Keep the original centre when the two readers see the same marker."""
    from math import dist
    if len(peaks)!=len(extra):raise ValueError('Different auxiliary timeline')
    result=[]
    for group,row in zip(peaks,extra):
        merged=group.copy()
        for x,y,q in row.tolist():
            if q>=175 and not any(dist(v[:2],(x,y))<=2 for v in merged):
                merged.append((x,y,q))
        result.append(merged)
    return result

