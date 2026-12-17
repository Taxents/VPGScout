"""Raw 6 Hz paired HUD reconstruction. No roster or contact claims."""
from collections import Counter, defaultdict
import numpy as np
from scipy.optimize import linear_sum_assignment
from .replay_motion import distance
from .solo_radar import select


def assignment(a,b,radius):
    """Maximise the number of admissible pairs, then minimise total distance."""
    if not a or not b:
        return []
    cost=np.asarray([[distance(p,q) for q in b] for p in a])
    i,j=linear_sum_assignment(np.where(cost<=radius,cost,1000.))
    return [(int(u),int(v),float(cost[u,v])) for u,v in zip(i,j) if cost[u,v]<=radius]


def register(primary,peer,live,cuts,periods):
    # Evaluate alignment separately on alternating 2 s blocks and their complement.
    # Exclude controls across a cut and require both sides on both partitions.
    report=[]
    valid=set()
    for lo,hi in periods:
        passed=True
        scores=[]
        for split in range(2):
            for side in range(2):
                counts=Counter()
                for t in range(lo+9,hi-9,3):
                    if (t//12)%2!=split or not all(k in peer and live[k] and k not in cuts for k in range(t-9,t+10)):
                        continue
                    a=primary[t][side]
                    if len(a)<5:
                        continue
                    groups=[peer[t][side],peer[t-9][side],peer[t+9][side],peer[t][1-side]]
                    if min(map(len,groups))<5:
                        continue
                    counts["samples"]+=1
                    counts["positions"]+=len(a)
                    for key,g in zip(("aligned","early","late","reversed"),groups):
                        counts[key]+=len(assignment(a,g,1.6))
                ok=counts["samples"]>=10 and counts["aligned"]>1.5*max(counts[k] for k in ("early","late","reversed"))
                passed &= ok
                scores.append(dict(split=split,side=side,passed=ok,**counts))
        report.append(dict(first=lo,stop=hi,passed=passed,scores=scores))
        if passed:
            valid.update(range(lo,hi))
    return valid,report


def track(rows,live,cuts):
    """Unit-capacity temporal assignment. Split at uncertain swaps or outages."""
    paths=[]
    prev=[]
    for t,points in enumerate(rows):
        if not live[t] or not 1<=len(points)<=11:
            prev=[]
            continue
        if t in cuts:
            prev=[]
        predicted=[]
        for path in prev:
            a=path[-1][1]
            b=path[-2][1] if len(path)>1 else a
            predicted.append([x+.65*(x-y) for x,y in zip(a[:2],b[:2])])
        matches={}
        for i,j,cost in assignment(predicted,points,2.1):
            if distance(prev[i][-1][1],points[j])>2.2:
                continue
            if any(k!=i and distance(p,points[j])<=cost+.6 for k,p in enumerate(predicted)):
                continue
            if any(k!=j and distance(predicted[i],p)<=cost+.6 for k,p in enumerate(points)):
                continue
            matches[j]=prev[i]
        prev=[]
        for j,p in enumerate(points):
            path=matches.get(j)
            if path is None:
                path=[]
                paths.append(path)
            path.append((t,p))
            prev.append(path)
    return [p for p in paths if len(p)>=3 and sum(q[2]>=200 for _,q in p)>=2]


def clean(frame):
    # A single local maximum must not become two physical players.
    counts=Counter(tuple(p[:2]) for group in frame for p in group)
    return [[p for p in group if counts[tuple(p[:2])]==1] for group in frame]


def presence(rows,live,cuts):
    """Spatial support is weaker than a persistent ID.

    Compute a unit-capacity matching across every adjacent pair. Retain
    internal detections supported from both directions without asserting that
    the path through a crossing is the correct player.
    """
    incoming=set()
    outgoing=set()
    for t in range(1,len(rows)):
        if t in cuts or not (live[t-1] and live[t]):
            continue
        for i,j,_ in assignment(rows[t-1],rows[t],2.2):
            outgoing.add((t-1,i))
            incoming.add((t,j))
    for t,i in sorted(incoming & outgoing):
        x,y,q=rows[t][i]
        if q>=200:
            yield t,(x,y,q)


def reconstruct(primary,peer,live,cuts,valid,*,context=False,locations=True):
    n=len(live)
    if len(primary)!=n:
        raise ValueError("Timeline mismatch")
    frames=[[[],[]] for _ in live]
    supports=[]
    for side in range(2):
        rows=[r[side] for r in primary]
        paths=track(rows,live,cuts)
        for key,path in enumerate(paths):
            for t,(x,y,q) in path:
                frames[t][side].append([x,y,key,q,"primary"])
        next_key=len(paths)
        if locations:
            loose=defaultdict(list)
            for t,p in presence(rows,live,cuts):
                if all(distance(p,q)>=1.35 for q in frames[t][side]):
                    loose[t].append(p)
            for t,group in loose.items():
                if len(frames[t][side])+len(group)>11:
                    continue
                for p in group:
                    if any(q is not p and distance(p,q)<1.35 for q in group):
                        continue
                    # Singleton keys cannot interpolate, inherit an identity,
                    # become an anchor, or establish that a runner continued.
                    frames[t][side].append([*p[:2],next_key,p[2],"location"])
                    next_key+=1
        aux=track([peer[t][side] if t in valid and t in peer else [] for t in range(n)],live,cuts)
        candidates=defaultdict(list)
        for k,path in enumerate(aux,next_key):
            anchors=[]
            for t,p in path:
                near=[r for r in frames[t][side] if distance(r,p)<=2.4]
                if len(near)==1 and near[0][4]=="primary" and distance(near[0],p)<=1.35:
                    anchors.append(t)
            # Only add independent readings between two pairs of local anchors.
            if len(anchors)<4 and not context:
                continue
            for t,p in path:
                if p[2]<180:
                    continue
                if any(distance(p,r)<2.4 for r in frames[t][side]):
                    continue
                a=max((u for u in anchors if u<t),default=-1)
                b=min((u for u in anchors if u>t),default=n)
                basis="track"
                if not (len(anchors)>=4 and anchors[1]<t<anchors[-2] and b-a<=19):
                    # The target can be invisible in the primary for an entire
                    # passage. Use other players as local registration witnesses.
                    if not context or p[2]<210 or t-path[0][0]<2 or path[-1][0]-t<2:
                        continue
                    a,b=t-2,t+2
                    if not all(len(assignment(primary[u][side],peer[u][side],1.35))>=4
                               for u in (a,t,b)):
                        continue
                    basis="context"
                if any(distance(p,r)<.5 for r in frames[t][1-side]):
                    continue
                candidates[t].append(([*p[:2],k,p[2],"peer"],a,b,basis))
        for t,group in candidates.items():
            if len(frames[t][side])+len(group)>11:
                continue
            for p,a,b,basis in group:
                if any(q is not p and distance(p,q)<2 for q,*_ in group):
                    continue
                frames[t][side].append(p)
                supports.append([t,side,p[2],a,b,basis])
    # Enforce shared pixel capacity even across feeds and teams.
    for frame in frames:
        for side in range(2):
            frame[side][:]=[p for p in frame[side] if p[4]!="peer" or
                            all(distance(p,q)>=.5 for q in frame[1-side])]
    return frames,[v for v in supports if any(p[2]==v[2] for p in frames[v[0]][v[1]])]


def gold(raw,frames,live,cuts):
    points=[]
    for t,row in enumerate(raw):
        g=[(int(p[0]),int(p[1])) for p in row if p[4]>=218]
        points.append(g[0] if live[t] and len(g)==1 and sum(map(len,frames[t]))>=10 else None)
    return [p if p and any(0<=j<len(points) and points[j] and max(j,t) not in cuts
             and distance(p,points[j])<=7.5 for j in (t-1,t+1)) else None for t,p in enumerate(points)]


def mask_test(primary,peer,live,cuts,valid,length):
    # Withhold entire primary HUD blocks. A peer can recover locations, never names.
    hidden={i for i in valid if 0<=i<len(live) and live[i] and 6<=i%36<6+length}
    blind=[[[],[]] if t in hidden else f for t,f in enumerate(primary)]
    frames,_=reconstruct(blind,peer,live,cuts,valid)
    report=[]
    for s in range(2):
        errors=[]
        counts=Counter()
        for t in sorted(hidden):
            truth=[p for p in primary[t][s] if p[2]>=200]
            pts=frames[t][s]
            counts["reference"]+=len(truth)
            counts["returned"]+=len(pts)
            errors.extend(d for _,_,d in assignment(pts,truth,1.6))
        report.append(dict(side=s,**counts,matched=len(errors),
            matched_p50_p95=np.percentile(errors,[50,95]).tolist() if errors else None))
    return report


def lane_test(primary,peer,live,cuts,periods):
    """Hide a moving fifth of the pitch, retaining nearby registration anchors."""
    def hidden(t,p):
        return int((p[0]-13)//40)==(t//24)%5
    blind=[[[p for p in side if not hidden(t,p)] for side in f] for t,f in enumerate(primary)]
    valid,_=register(blind,peer,live,cuts,periods)
    frames,links=reconstruct(blind,peer,live,cuts,valid,context=True)
    basis={(t,s,k):b for t,s,k,_,_,b in links}
    report=defaultdict(Counter)
    for t,f in enumerate(frames):
        if t not in valid or not live[t]:
            continue
        for side,group in enumerate(f):
            targets=[p for p in primary[t][side] if hidden(t,p) and p[2]>=200]
            pts=[p for p in group if p[4]=="peer" and hidden(t,p)]
            report["all"]["reference"]+=len(targets)
            for p in pts:
                report[basis[t,side,p[2]]]["returned"]+=1
            for i,j,d in assignment(pts,targets,1.6):
                report[basis[t,side,pts[i][2]]]["matched"]+=1
    return report
