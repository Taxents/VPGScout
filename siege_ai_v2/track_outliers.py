"""Reject a short disconnected colour track only with corroborating HUD evidence."""
from collections import defaultdict
from itertools import groupby
from .replay_motion import distance,between
from .marker_witness import timing,aligned


def candidates(frames,live,cuts):
    paths=defaultdict(list)
    for i,fr in enumerate(frames):
        for p in fr['team']:paths[p[0]].append((i,p))
    for k,path in paths.items():
        groups=[list(v) for _,v in groupby(path,key=lambda r:r[1][3])]
        for left,g,right in zip(groups,groups[1:],groups[2:]):
            a,p=left[-1]
            b,q=right[0]
            start,u=g[0]
            end,v=g[-1]
            if (b-a>21 or start-a>12 or b-end>12 or end-start>9 or
                len(left)<3 or len(right)<3 or min(p[4],q[4])<.8 or
                distance(p[1:3],q[1:3])>5 or
                distance(p[1:3],u[1:3])<8+2*(start-a) or
                distance(v[1:3],q[1:3])<8+2*(b-end)):continue
            if any(not live[t] or (t>a and t in cuts) for t in range(a,b+1)):continue
            # A coordinated relocation can be a set piece without a camera cut.
            other={r[0]:r for r in frames[a]['team'] if r[0]!=k}
            shared=[r for r in frames[b]['team'] if r[0] in other]
            if sum(other[r[0]][3]==r[3] for r in shared)<2:continue
            if sum(distance(other[r[0]][1:3],r[1:3])>2*(b-a)+1.1 for r in shared)>=2:continue
            yield k,a,b,p,q,g


def quarantine(tr,live,cuts,temporal,labels):
    frames=tr['frames']
    if (tr['fps']!=6 or live is None or len(live)!=len(frames) or temporal is None
            or len(temporal)!=2*len(frames) or tr.get('opening_mode')=='triangles'):return
    possible=list(candidates(frames,live,set(cuts)))
    if not possible:return
    if any(r.ndim!=2 or r.shape[1]!=13 for r in temporal):return
    rows=[r[:,:8] for r in temporal[1::2]]
    scores=timing(tr,rows)
    held=[]
    for k,a,b,p,q,g in possible:
        if not aligned(scores,a,b):continue
        support=[]
        for t in range(a+1,b):
            xy=between(p[1:3],q[1:3],(t-a)/(b-a))
            peaks=[r for r in rows[t].tolist() if r[6]==k and r[7]>=190 and r[2]>max(r[3:6])]
            if len(peaks)==1 and distance(xy,peaks[0][:2])<=2.5:support.append(t)
        if len(support)<4 or sum(g[0][0]<=t<=g[-1][0] for t in support)<2:continue
        held.append(dict(symbol=k,left=a,right=b,readings=g,support=support))
    if not held:return
    for h in held:
        for i,p in h['readings']:
            frames[i]['team'].remove(p)
            tr['counts'][labels[h['symbol']]]-=1
    tr['rejected_tracks']=held

def excursions(tr,live,cuts,primary,temporal,labels):
    """Quarantine an impossible out-and-back within one otherwise good segment."""
    from .trajectory import evidence,resolve
    frames=tr['frames']
    if (tr['fps']!=6 or tr.get('opening_mode')=='triangles' or live is None or
            len(frames)!=len(live) or not primary or not temporal or
            len(primary)!=len(temporal) or len(primary)!=2*len(frames)):return []
    cuts=set(cuts)
    paths=defaultdict(list)
    for i,f in enumerate(frames):
        for p in f['team']:paths[p[0]].append((i,p))
    scores=None
    held=[]
    for k,path in paths.items():
        for (a,l),(t,p),(b,r) in zip(path,path[1:],path[2:]):
            if not (l[3]==p[3]==r[3] and 2<=t-a<=5 and 2<=b-t<=5):continue
            if min(l[4],r[4])<.64 or max(l[4],r[4])<.8:continue
            if min(distance(l[1:],p[1:])-2*(t-a),distance(p[1:],r[1:])-2*(b-t))<.2:continue
            if distance(l[1:],r[1:])>1.5*(b-a)+1:continue
            if any(not live[i] or i in cuts for i in range(a,b+1)):continue
            if scores is None:
                if any(v.ndim!=2 or v.shape[1]!=13 for rows in (primary,temporal) for v in rows):return []
                scores=[timing(tr,[v[:,:8] for v in rows[1::2]]) for rows in (primary,temporal)]
            if not all(aligned(s,a,b) for s in scores):continue
            # Rebuild solely from the original observations surrounding the spike.
            pool=evidence([v for j in range(2*a,2*b+2) for v in (primary[j],temporal[j])])[k]
            mid=4*(t-a)+2
            pool.pop(mid,None)
            end=4*(b-a)+2
            alt=resolve((2,*l[1:3],l[4]),(end,*r[1:3],r[4]),pool,24,False)
            if not alt:continue
            pred,peaks=alt
            if distance(p[1:],pred[mid])<5:continue
            strong=[j for j,x,y,q in peaks if q>=.75]
            if len(strong)<8 or not all(any(0<(j-mid)*d<=4 for j in strong) for d in (-1,1)):continue
            if any(q>=.7 and distance((x,y),p[1:])<1.6 for j in range(mid-4,mid+5)
                   for _,x,y,q in pool.get(j,())):continue
            if any(distance(pred[4*(i-a)+2],other[1:])<1.6 for i in range(a+1,b)
                   for other in frames[i]['team'] if other[0]!=k):continue
            held.append(dict(symbol=k,left=a,right=b,readings=[(t,p)],reason='excursion',
                support=sorted({a+j//4 for j in strong})))
    anchors={(h['symbol'],i) for h in held for i in (h['left'],h['right'])}
    held=[h for h in held if (h['symbol'],h['readings'][0][0]) not in anchors]
    for h in held:
        i,p=h['readings'][0]
        frames[i]['team'].remove(p)
        tr['counts'][labels[h['symbol']]]-=1
    if held:tr.setdefault('rejected_tracks',[]).extend(held)
    return held
