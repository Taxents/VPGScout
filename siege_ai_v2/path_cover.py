"""Offline one-to-one fragment assignment for an anonymous 11v11 HUD."""
from collections import defaultdict, Counter
import numpy as np
from scipy.optimize import linear_sum_assignment
from .weak_paths import colours, conflict, weak_points, contradicted
from .replay_motion import between, distance, curve


def cover(edges,margin):
    """Minimum-cost path cover on a forward DAG, split at independent subgraphs.
    Edge values are savings versus leaving both ends open. Each outgoing
    endpoint has a private unmatched option. Re-solve without a chosen edge
    to test the strongest alternative including multi-player exchanges.
    """
    adj=defaultdict(set)
    for a,b in edges:
        adj[0,a].add((1,b))
        adj[1,b].add((0,a))
    seen=set()
    for root in adj:
        if root in seen:continue
        queue=[root]
        group=[[],[]]
        while queue:
            node=queue.pop()
            if node in seen:continue
            seen.add(node)
            group[node[0]].append(node[1])
            queue.extend(adj[node]-seen)
        left,right=map(sorted,group)
        n,m=len(left),len(right)
        if max(n,m)>128:continue
        matrix=np.zeros((n,m+n))
        for i,a in enumerate(left):
            for j,b in enumerate(right):matrix[i,j]=edges.get((a,b),0.)
        rows,cols=linear_sum_assignment(matrix,maximize=True)
        best=matrix[rows,cols].sum()
        for i,j in zip(rows,cols):
            gain=matrix[i,j]
            if gain<margin:continue
            matrix[i,j]=0.
            alt=matrix[linear_sum_assignment(matrix,maximize=True)].sum()
            matrix[i,j]=gain
            if best-alt>=margin:yield left[i],right[j],round(float(best-alt),3)


def candidates(solo,raw,live,cuts,side):
    frames=solo['frames']
    labels=colours(raw) if side==0 else None
    peaks=weak_points(raw,side)
    paths=defaultdict(dict)
    starts=defaultdict(list)
    used=set()
    occupied=[[p[:2] for p in f[side]] for f in frames]
    for w in solo.get('contrast',()):
        if w['side']!=side:continue
        used.update(((w['src'],1),(w['dst'],-1)))
        for t,p in enumerate(w['points'],w['end']+1):occupied[t].append(p)
    for t,fr in enumerate(frames):
        for x,y,k,q in fr[side]:paths[k][t]=(x,y,q)
    for k,path in paths.items():
        if (k,-1) not in used:starts[min(path)].append(k)
    edges={}
    options={}
    for src,a in paths.items():
        if (src,1) in used:continue
        i=max(a)
        if not live[i]:continue
        for j in range(i+1,min(i+11,len(frames))):
            if j in cuts or not live[j]:break
            dt=j-i
            for dst in starts[j]:
                b=paths[dst]
                if distance(a[i],b[j])>1.1+2*dt:continue
                flanks=[(a,i,-1),(b,j,1)]
                strong=all(t+sign*u in path and path[t+sign*u][2]>=145
                           and live[t+sign*u] and (u==0 or t+sign*u+(sign<0) not in cuts)
                           for path,t,sign in flanks for u in range(3))
                if strong and conflict(labels,a,b,i,j):continue
                mid=between(a[i][:2],b[j][:2],.5)
                errors=[]
                for path,t,sign in flanks:
                    n=2 if t+2*sign in path else int(t+sign in path)
                    expect=between(path[t][:2],path[t+n*sign][:2],-dt/(2*n)) if n else path[t]
                    errors.append(distance(mid,expect))
                cost=.22*dt+.68*sum(errors)+.4*max(errors)
                if not strong:cost+=.55
                if cost>=5:continue
                # Even incomplete neighbours and immediate handoffs compete.
                edges[src,dst]=5-cost
                if dt==1 or not strong or max(errors)>1.65:continue
                track={t:path[t][:2] for path,t0,sign in flanks for t in (t0,t0+sign,t0+2*sign)}
                pts={}
                for t in range(i+1,j):
                    line=between(track[i],track[j],(t-i)/dt)
                    bend=curve(track,i,j,t)
                    if distance(line,bend)>1.1:break
                    pos=between(line,bend,.5)
                    if len(occupied[t])>=11 or any(distance(pos,q)<2 for q in occupied[t]):break
                    pts[t]=pos
                if len(pts)!=dt-1 or contradicted(peaks,pts):continue
                hits=sum(any(distance(q,p)<1.35 for q in peaks[t]) for t,p in pts.items())
                if dt>7 and hits<2:continue
                # A partially appearing dot can be the start of a different
                # run. Assignment margin only compares the surviving edges,
                # so it cannot identify a player whose real exit is hidden.
                # Require independent support for weak endpoints or a sharp
                # change of direction through a gap. Keep this edge in the
                # competing graph even when it cannot supply an identity.
                vx,vy=a[i][0]-a[i-2][0],a[i][1]-a[i-2][1]
                wx,wy=b[j+2][0]-b[j][0],b[j+2][1]-b[j][1]
                dx,dy=b[j][0]-a[i][0],b[j][1]-a[i][1]
                turn=(dx*dx+dy*dy>=4 and any(x*x+y*y>=4 and dx*x+dy*y<=0
                                              for x,y in ((vx,vy),(wx,wy))))
                if not hits and (min(a[i][2],b[j][2])<190 or turn):continue
                options[src,dst]=dict(src=src,dst=dst,side=side,end=i,start=j,points=list(pts.values()),method='path cover')
    for src,dst,gap in cover(edges,2.4):
        if (src,dst) not in options:continue
        w=options[src,dst]
        if len(w['points'])>3:continue
        yield dict(w,margin=gap)


def join(solo,raw,live,cuts):
    from .fragment_motion import join as conservative
    baseline=conservative(solo,raw,live,cuts)
    return baseline+additional(dict(solo,contrast=[*solo.get('contrast',()),*baseline]),raw,live,cuts)


def additional(solo,raw,live,cuts):
    if not len(raw)==len(live)==len(solo['frames']):raise ValueError('Different source lengths')
    if solo.get('analysis_eligible',False):raise ValueError('Playback only')
    links=[w for side in range(2) for w in candidates(solo,raw,live,cuts,side)]
    extra=Counter((i,w['side']) for w in solo.get('contrast',()) for i in range(w['end']+1,w['start']))
    busy=defaultdict(list)
    rejected=set()
    for idx,w in enumerate(links):
        side=w['side']
        for t,p in enumerate(w['points'],w['end']+1):
            row=busy[t,side]
            for other,q in row:
                if distance(p,q)<2:rejected.update((idx,other))
            row.append((idx,p))
            if len(row)+len(solo['frames'][t][side])+extra[t,side]>11:rejected.update(j for j,_ in row)
    return [w for i,w in enumerate(links) if i not in rejected]
