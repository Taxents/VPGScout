"""Identify whole-team relocations across a HUD fade before attributing play."""
from collections import Counter
from itertools import groupby
from .replay_motion import distance


def stable(rows,edge,step):
    # Take the closest unambiguous reading, with independent temporal support.
    out={}
    for i in range(edge,edge+5*step,step):
        dots=[p for p in rows[i].tolist() if p[7]>=190 and p[2]>max(p[3:6])]
        counts=Counter(p[6] for p in dots)
        for p in dots:
            if counts[p[6]]==1:out.setdefault(p[6],[]).append((i,p[:2]))
    confirmed={}
    for k,path in out.items():
        for j,(t,p) in enumerate(path):
            if any(distance(p,q)<=1.1+2*abs(s-t) for s,q in path[j+1:]):
                confirmed[k]=(t,p)
                break
    # Compression can create extra colour peaks. Resolve only when exactly
    # one compact cluster persists, including the nearest frame.
    for p in rows[edge].tolist():
        k=p[6]
        if k in confirmed or p[7]<235:continue
        support=0
        rivals=[]
        for i in range(edge,edge+5*step,step):
            candidates=[q for q in rows[i].tolist() if q[6]==k and q[7]>=190]
            support+=any(distance(p,q)<2.5 and q[7]>=235 for q in candidates)
            rivals.append([q for q in candidates if distance(p,q)>=2.5 and q[7]>=235])
        if support>=4 and not any(sum(any(distance(q,v)<2.5 for v in group) for group in rivals)>=3
                                  for row in rivals for q in row):
            confirmed[k]=(edge,p[:2])
    return confirmed


def relocations(symbols,live,cuts,fps):
    if fps!=6 or not symbols or symbols.get('layout','circles')!='circles':return []
    paired=symbols.get('paired')
    if not paired or len(paired)!=2*len(live):return []
    rows=paired[1::2]
    if any(v.ndim!=2 or v.shape[1]!=13 for v in rows):return []
    opponents=[int((v[:,3]>=160).sum()) for v in rows]
    result=[]
    for faint,group in groupby(range(len(live)),lambda i:opponents[i]<=2):
        if not faint:continue
        hole=list(group)
        a,b=hole[0]-1,hole[-1]+1
        if not 2<=len(hole)<=9 or a<4 or b+4>=len(live):continue
        if min(opponents[a],opponents[b])<7:continue
        if any(not live[t] or t in cuts for t in range(a-4,b+5)):continue
        before,after=stable(rows,a,-1),stable(rows,b,1)
        jumps=[]
        for k in sorted(before.keys() & after.keys()):
            i,p=before[k]
            j,q=after[k]
            d=distance(p,q)
            if d>1.1+2*(j-i):jumps.append([int(k),i,j,round(d,2)])
        if len(jumps)>=3:
            result.append(dict(first=a+1,return_frame=b,jumps=jumps))
    return result

