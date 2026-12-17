"""Anonymous colour reacquisition in close company, never a roster assignment."""
from collections import Counter,defaultdict
from .replay_motion import distance,between,curve


def recover(rows,paths,cuts,links,gaps,labels):
    candidates=[]
    starts=defaultdict(list)
    # A colour can be shared by conflicting detections. No nearest-player fallback.
    counts=[Counter(row.values()) for row in labels]
    def signature(path,t,step):
        found=[]
        for i in range(t,t+4*step,step):
            if i not in path:break
            c=labels[i].get(path[i][:2])
            if not c:continue
            if counts[i][c]!=1:return
            found.append(c)
        if len(found)>=3 and len(set(found))==1:return found[0]
    for k,path in enumerate(paths):
        if k not in gaps:
            j=min(path)
            colour=signature(path,j,1)
            if colour:starts[j,colour].append(k)
    for k,a in enumerate(paths):
        if k in links:continue
        i=max(a)
        colour=signature(a,i,-1)
        if not colour:continue
        for j in range(i+2,min(len(rows),i+6)):
            if j in cuts or j-1 in cuts:break
            if any(counts[t][colour] for t in range(i+1,j)):continue
            for dest in starts[j,colour]:
                b=paths[dest]
                if distance(a[i],b[j])>2*(j-i)+.75:continue
                if not any(sum(distance(p,q)<4 for p in rows[t])>=2 for t,q in ((i,a[i]),(j,b[j]))):continue
                points={t:(a if t<=i else b)[t][:2] for t in (i-2,i-1,i,j,j+1,j+2)}
                mid=between(points[i],points[j],.5)
                if any(distance(between(points[t],points[n],-(j-i)/4),mid)>1.65 for t,n in ((i,i-2),(j,j+2))):continue
                proposal={}
                for t in range(i+1,j):
                    pos=curve(points,i,j,t)
                    if distance(pos,between(points[i],points[j],(t-i)/(j-i)))>.9:break
                    if len(rows[t])>=11 or any(distance(p,pos)<1.15 for p in rows[t]):break
                    proposal[t]=(*pos,0)
                if len(proposal)!=j-i-1:continue
                motion=[a[i-1],a[i],*proposal.values(),b[j],b[j+1]]
                if any(distance(x,y)>2.6 for x,y in zip(motion,motion[1:])):continue
                if any(distance(between(x[:2],z[:2],.5),y)>1 for x,y,z in zip(motion,motion[1:],motion[2:])):continue
                candidates.append((k,dest,proposal,colour))
    left=Counter(k for k,*_ in candidates)
    right=Counter(d for _,d,*_ in candidates)
    accepted=[]
    for k,d,pts,c in candidates:
        if left[k]!=1 or right[d]!=1:continue
        if any(len(rows[t])>=11 or any(distance(p,q)<1.15 for q in rows[t]) for t,p in pts.items()):continue
        for t,p in pts.items():rows[t].append(p)
        links[k]=d
        gaps[d]=pts
        accepted.append((k,d,pts,c))
    return accepted
