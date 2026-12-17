"""Match independently solved anonymous lineups and recover isolated missing tracks."""
from collections import Counter
import numpy as np
from scipy.spatial.distance import cdist
from scipy.optimize import linear_sum_assignment
from .state_geometry import METRES
from .state_tracklets import nearby
from .state_motion import table
from .continuous_replay import shots
from .path_completion import gaps


def residual(left,right):
    """Leave one player unmatched. Reject a near-equivalent alternate omission."""
    known=left[left[:,2]!=7,:2]
    if len(known)!=10 or len(right)!=11 or 7 in right[:,2]:return
    cost=cdist(known*METRES,right[:,:2]*METRES)
    r,c=linear_sum_assignment(cost)
    missing=next(iter(set(range(11))-set(c)))
    if right[missing,2] not in (1,4):return
    errors=cost[r,c]
    if max(errors)>3.4 or np.median(errors)>1.3 or min(cost[:,missing])<1.6:return
    # Requiring the candidate to be used in the best alternative assignment
    # avoids identifying a slot by subtracting an ambiguous pair.
    forced=cost.copy()
    forced[:,missing]-=1000
    u,v=linear_sum_assignment(forced)
    if cost[u,v].sum()-errors.sum()<1.1:return
    return missing


def candidates(fs,donor):
    for i,(f,g) in enumerate(zip(fs,donor,strict=True)):
        if not (f['live'] and g['live']) or f.get('stop') or g.get('stop'):continue
        for s,key in enumerate(('team','other')):
            weak=[j for j,p in enumerate(f[key]) if p[3]==7]
            if len(weak)!=1:continue
            p,q=[np.array([v[1:4] for v in h[key]]) for h in (f,g)]
            k=residual(p,q)
            if k is None:continue
            yield i,11*s+weak[0],11*s+k,q[k,:2]*METRES


def propose(fs,donor):
    matches={(i,j):(k,p) for i,j,k,p in candidates(fs,donor)}
    # Keep each burst inside a continuous shot in both feeds.
    for a,b in shots(fs):
        pos=np.array([table(f)[:22] for f in fs[a:b]])
        xy=pos[:,:,:2]*METRES
        for j in np.flatnonzero((pos[:,:,2]==7).any(0)).tolist():
            for l,r in gaps(0,b-a,lambda i:pos[i,j,2]==7):
                if any(k==j for f in fs[max(a,a+l-1):a+r] for k,_ in f.get('motion30',[])):continue
                hits={t:matches[t,j] for t in range(a+l,a+r) if (t,j) in matches}
                if not hits:continue
                groups=[]
                for t,(k,p) in hits.items():
                    if not groups or t-groups[-1][-1]>3:
                        groups.append([t])
                        continue
                    u=groups[-1][-1]
                    source,prev=hits[u]
                    if (source!=k or np.linalg.norm(p-prev)>2.3*(t-u)
                        or any(donor[h]['cut'] or not donor[h]['live'] or donor[h].get('stop')
                               or fs[h].get('stop') for h in range(u+1,t+1))):
                        groups.append([t])
                    else:groups[-1].append(t)
                for ids in sorted(groups,key=len,reverse=True):
                    if len(ids)<4 or len(ids)<.7*(ids[-1]-ids[0]+1):continue
                    start,end=ids[0]-a,ids[-1]-a
                    if start-l>12 or r-end>13:continue
                    # A distant flanking position can be another track.
                    anchors={i-a:hits[i][1] for i in ids}
                    if l:anchors[l-1]=xy[l-1,j]
                    if r<len(xy):anchors[r]=xy[r,j]
                    ts=sorted(anchors)
                    path=np.column_stack([np.interp(np.arange(l,r),ts,v)
                                          for v in zip(*(anchors[t] for t in ts))])
                    trial=xy.copy()
                    trial[l:r,j]=path
                    lo,hi=max(0,l-1),min(len(xy),r+1)
                    if np.linalg.norm(np.diff(trial[lo:hi,j],axis=0),axis=1).max()>2.35:continue
                    if np.any(nearby(trial,j,lo,hi)<np.minimum(.75,nearby(xy,j,lo,hi))-1e-6):continue
                    # Only the bracketed stretch gains support. Both outer
                    # tails remain uncertain even when a new guide is smoother.
                    source=hits[ids[0]][0]
                    # Check whether both reconstructions meet again beyond
                    # the gap. A forecast alone is never the far anchor.
                    if end<r-1 and r-end<=10 and r<len(xy):
                        for t in range(a+r,min(b,ids[-1]+16)):
                            if any(not donor[h]['live'] or donor[h]['cut'] or donor[h].get('stop')
                                   or fs[h].get('stop') for h in range(ids[-1]+1,t+1)):break
                            q=table(donor[t])[source]
                            if q[2]==7 or pos[t-a,j,2]==7:break
                            if pos[t-a,j,2] not in (1,3,4):continue
                            if (np.linalg.norm(q[:2]*METRES-xy[t-a,j])<2.2 and
                                np.linalg.norm(xy[t-a,j]-hits[ids[-1]][1])<1.6*(t-ids[-1]) and
                                any(table(donor[h])[source,2] in (1,4) for h in range(a+r,t+1))):
                                ids=ids+[t]
                            break
                    yield j,a+l,(path/METRES).round(3).tolist(),ids,source
                    xy=trial
                    break


def recover(fs,donor):
    """Diagnostic proposals only. Production requires independent marker checks."""
    if any('lineup_match' in f for f in fs):raise ValueError('Already matched')
    stats=Counter()
    for j,start,path,hits,k in list(propose(fs,donor)):
        side=('team','other')[j//11]
        for t,p in enumerate(path,start):
            f=fs[t]
            old=f[side][j%11]
            if old[3]!=7:raise ValueError('Occupied slot')
            players=f[side].copy()
            valid=hits[0]<=t<=hits[-1]
            players[j%11]=[old[0],*p,6 if valid else 7,old[4]]
            f[side]=players
            if valid:
                f['supports']={**f['supports'],side:{**f['supports'][side],str(old[0]):hits}}
            f.setdefault('lineup_match',{})[str(j)]=[k,hits,old]
            stats['recovered' if valid else 'guides']+=1
        stats['runs']+=1
        stats['hits']+=len(hits)
    return stats
