"""Two-player crossing hypotheses near control. Never propagate a name through contact."""
from math import dist
from collections import Counter
from .scouting_actions import position,boundary
from .scouting_response import direct


def alternatives(points):
    """Minimum squared change in velocity for each exit permutation.

    Keep both preceding permutations as state. Lock the entry and exit pairs
    of samples to measure velocities on their own side of the crossing.
    """
    if len(points)<5:
        raise ValueError("insufficient approach and departure")
    states={(0,0):(0.,[0,0])}
    for t in range(2,len(points)):
        after={}
        for (u,v),(cost,path) in states.items():
            for w in ([v] if t==len(points)-1 else [0,1]):
                value=cost
                for j in (0,1):
                    a,b,c=points[t-2][j^u],points[t-1][j^v],points[t][j^w]
                    value+=sum((x-2*y+z)**2 for x,y,z in zip(a,b,c))
                if (v,w) not in after or value<after[v,w][0]:
                    after[v,w]=(value,path+[w])
        states=after
    return [states[k,k] for k in (0,1)]


def assess(frames,a,b,k,j):
    if a<3 or b+3>len(frames) or b-a>12:
        return None
    samples=frames[a-3:b+3]
    side=k//11
    points=[]
    for f in samples:
        if boundary(f) or f.get("cut") or len(f[("team","other")[side]])!=11:
            return None
        if not direct(f,k) or not direct(f,j):
            return None
        pair=[position(f,k),position(f,j)]
        for other in range(side*11,side*11+11):
            if other in (k,j):
                continue
            if f[("team","other")[side]][other%11][3]==7 or min(dist(p,position(f,other)) for p in pair)<1.8:
                return None
        points.append(pair)
    if any(dist(*p)<1.8 for p in points[:3]+points[-3:]):
        return None
    options=alternatives(points)
    winner=int(options[1][0]<options[0][0])
    path=options[winner][1]
    if any(dist(p[j^u],q[j^v])>3 for p,q,u,v in zip(points,points[1:],path,path[1:]) for j in (0,1)):
        return None
    # Shorten each endpoint independently. A change in preference forces abstention.
    tests=[options,alternatives(points[1:]),alternatives(points[:-1])]
    gaps=[x[1-winner][0]-x[winner][0] for x in tests]
    return dict(start=a-3,end=b+3,contact=a,clear=b,slot=k,target=j,
                hypothesis=("swap" if winner else "same") if min(gaps)>.25 else "ambiguous",
                costs=[round(x[0],3) for x in options],margin=round(min(gaps),3),uid=None)


def near_controls(frames,spells):
    found={}
    rejected=set()
    for s in spells:
        k=s["slot"]
        side=k//11
        for t in range(max(0,s["start"]-6),min(len(frames),s["end"]+6)):
            for j in range(side*11,side*11+11):
                if j==k:
                    continue
                def close(i):
                    f=frames[i]
                    return (not boundary(f) and len(f[("team","other")[side]])==11 and
                            direct(f,k) and direct(f,j) and dist(position(f,k),position(f,j))<1.8)
                if not close(t):
                    continue
                a,b=t,t+1
                while a and close(a-1):
                    a-=1
                while b<len(frames) and close(b):
                    b+=1
                key=(a,b,min(k,j),max(k,j))
                if key in rejected:
                    continue
                if key not in found:
                    result=assess(frames,*key)
                    if result is None:
                        rejected.add(key)
                        continue
                    found[key]=dict(result,controls=[])
                if s["start"] not in found[key]["controls"]:
                    found[key]["controls"].append(s["start"])
    cases=[found[key] for key in sorted(found)]
    return dict(cases=cases,excluded=len(rejected),counts=dict(Counter(r["hypothesis"] for r in cases)),publication=False)
