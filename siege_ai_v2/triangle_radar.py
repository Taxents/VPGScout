"""Alternate HUD showing the broadcast team as triangles against blue discs."""
from collections import Counter
import math
from .classic_radar import WEIGHTS

MODEL=WEIGHTS.with_name('triangle-radar-v2.pt')


def clean(row):
    from .lineup_tracking import usable
    points=usable(row)
    if len(points)>80:return []
    # Long HUD bars and pitch markings often yield near-collinear copies.
    repeats=Counter((k,y) for x,y,k,q in points if k>1 and q>=.65)
    return [[x,y,k,q] for x,y,k,q in points if (k==1 and q>=.88) or
        (k>1 and q>=.65 and sum(repeats[k,v] for v in range(y-2,y+3))<=2)]


def opening(rows,fps):
    """Require both keepers, repeated opposing discs and a compact defending side."""
    for i,fr in enumerate(rows):
        if not 19<=len(fr)<=30:continue
        for side in (0,1):
            def depth(x):
                return 208-x if side else x-14
            own=[p for p in fr if p[2]>=4 and p[3]>=.74 and depth(p[0])<96]
            if len(own)!=11 or len({p[2] for p in own})<9:continue
            if not any(depth(x)<=11 and abs(y-64)<10 for x,y,k,q in own):continue
            def ready(row):
                opp=[(x,y) for x,y,k,q in row if k==1 and q>.9 and depth(x)>90]
                return (8<=len(opp)<=11 and any(depth(x)>180 and abs(y-64)<10 for x,y in opp)
                    and any(abs(x-111)<8 and abs(y-64)<10 for x,y in opp))
            if not ready(fr):continue
            # At first movement the ball can be hidden behind the centre player.
            # Require multiple nearby frames rather than a single colour pattern.
            repeat=0
            for other in rows[i+1:i+1+max(2,round(fps*.55))]:
                if not ready(other):continue
                hits=sum(any(k==kind and math.hypot(u-x,v-y)<6 for u,v,kind,score in other)
                         for x,y,k,q in own)
                if hits>=7:repeat+=1
            if repeat>=2:return i,own,side


def bind(rows,slots,fps,cuts):
    """Conservative local votes. Never infer a missing colour by elimination."""
    first={tuple(p[:2]):p[2] for p in rows[0] if p[2]>=4}
    count=Counter(first.values())
    for slot in slots:
        point=slot['point']
        k=first[tuple(point)]
        if count[k]!=1 or slot['margin']<5:continue
        support=[]
        for j,row in enumerate(rows[:max(4,round(fps*.8))]):
            if j in cuts and j>0:break
            matches=[p for p in row if p[2]==k and p[3]>.74]
            if len(matches)!=1:continue
            x,y,_,q=matches[0]
            if math.dist((x,y),point)>2+16*j/fps:continue
            support.append(q)
        clear=sum(q>=.9 for q in support)
        if len(support)>=3 and clear>=2:
            slot.update(symbol=k,reads=len(support),clear=clear,support=round(sum(support),2))

