"""Distinguish a scoreboard fading over play from the end of a playable shot."""
from itertools import groupby
import numpy as np


def continuous_radar(rows,a,b):
    # Prove continuity at every camera step, including both boundaries.
    # Require reciprocal matches on both teams. Reject repeated textures.
    moving=[False,False]
    prior=None
    for i in range(a-1,b+1):
        row=rows[2*i+1]
        groups=[row[row[:,j]>=180,:2].astype(float) for j in (2,3)]
        if len(groups[0])<5 or not 5<=len(groups[1])<=13:return False
        if prior is not None:
            for side,(prev,cur) in enumerate(zip(prior,groups)):
                d=((prev[:,None,:]-cur[None,:,:])**2).sum(axis=2)
                choices=d.argmin(axis=1)
                matches=(d.min(axis=1)<=16)&(d.argmin(axis=0)[choices]==np.arange(len(prev)))
                if matches.sum()<4:return False
                # A line of defenders can match its neighbours after a cut.
                # Reject a wholesale shift even when nearest centres overlap.
                if (len(prev)==len(cur) and np.linalg.norm(prev.mean(0)-cur.mean(0))>18
                        and (d.min(axis=0)>100).sum()>=2 and (d.min(axis=1)>100).sum()>=2):
                    return False
                if (matches & (d.min(axis=1)>0)).sum()>=2:moving[side]=True
        prior=groups
    return all(moving)


def fades(live,hard,rows,fps):
    if fps!=6 or not rows or len(rows)!=2*len(live):return []
    result=[]
    for visible,g in groupby(range(len(live)),lambda i:bool(live[i])):
        if visible:continue
        missed=list(g)
        a,b=missed[0],missed[-1]+1
        if len(missed)>24 or a<6 or b+6>len(live):continue
        if not all(live[a-6:a]) or not all(live[b:b+6]):continue
        if any(t in hard for t in range(a-5,b+6)):continue
        if continuous_radar(rows,a,b):result.append((a,b))
    return result
