"""Join camera and radar sightings inside a single live passage. Playback only."""
from collections import defaultdict
from .replay_motion import distance,between
from .marker_witness import timing,aligned
from .trajectory import search,merge


def holes(path,live,cuts):
    left=start=None
    for i,ok in enumerate(live):
        if not ok or i in cuts:
            if start is not None and left is not None:yield left,start,i-1,None
            start=left=None
        if not ok:continue
        if i in path:
            if start is not None:yield left,start,i-1,i
            left=i
            start=None
        elif start is None:start=i
    if start is not None and left is not None:yield left,start,len(live)-1,None


def solve(k,path,left,start,end,right,cam,rows):
    # The last supported measurement on an open side is a hard stop.
    pool=defaultdict(list)
    agreed=[]
    for t in range(start,end+1):
        p=cam.get(t)
        marked=p and p[2]>=.65
        for tick in (2*t,2*t+1):
            choices=[(tick,x,y,q/255) for x,y,s,o,b,r,c,q,*_ in rows[tick].tolist()
                     if c==k and q>=115 and s>max(o,b,r)]
            if marked and tick==2*t+1:
                close=[r for r in choices if distance(r[1:3],p)<1.5 and r[3]>=.7]
                if len(close)==1 and p[2]>=.75:
                    agreed.append(t)
                pool[tick]=[(tick,*p[:2],p[2])]
            else:pool[tick]=choices
    if len(agreed)<2:return
    a=left if left is not None else agreed[0]
    b=right if right is not None else agreed[-1]
    if b-a<3 or b-a>90:return
    def supported(i,step):
        return any(j in cam and cam[j][2]>=.75 and distance(cam[j],cam[i])<=1.1+2*abs(j-i)
                   for j in (i+step,i+2*step) if a<=j<=b)
    if left is None and not supported(a,1):return
    if right is None and not supported(b,-1):return
    if any(v-u>27 for u,v in zip([a]+agreed,agreed+[b])):return
    def anchor(i):
        if i in path:
            x,y,seg,q=path[i]
            return (2*i+1,x,y,q)
        return (2*i+1,*cam[i])
    first,last=anchor(a),anchor(b)
    if min(first[3],last[3])<.65:return
    chain=search(first,last,pool,12,limit=1.01)
    if not chain:return
    solid=[p for p in chain if p[3]>=.65]
    if len(solid)<.65*(b-a) or any(v[0]-u[0]>12 for u,v in zip(solid,solid[1:])):return
    pred={first[0]:list(first[1:3])}
    for u,v in zip(chain,chain[1:]):
        for t in range(u[0]+1,v[0]+1):
            pred[t]=between(u[1:3],v[1:3],(t-u[0])/(v[0]-u[0]))
    samples=[]
    for i in range(max(a,start),min(b,end)+1):
        xy=pred[2*i+1]
        if i in cam and cam[i][2]>=.72 and distance(xy,cam[i])>1.8:return
        samples.append((i,xy))
    if any(distance(pred[2*i+1],cam[i])>1.25 for i in agreed):return
    if any(distance(pred[t],pred[t+2])>3.08 for t in range(2*a+1,2*b+1,2)):return
    # Reject a second plausible same-colour path during an unmarked stretch.
    observed={r[0] for r in solid}
    for tick in range(first[0]+1,last[0]):
        def reachable(p,step):
            j=tick+step
            if any(r[3]>=.7 and distance(r[1:3],p[1:3])<=2.01 for r in pool[j]):return True
            if j in observed:return distance(p[1:3],pred[j])<=2.01
            j+=step
            return j not in observed or distance(p[1:3],pred[j])<=2.97
        if any(p[3]>=.8 and 2<distance(pred[tick],p[1:3])<4
               and reachable(p,-1) and reachable(p,1) for p in pool[tick]):return
    seg=path[left if left is not None else right][2]
    return dict(symbol=k,left=a,right=b,segment=seg,end_segment=path[right][2] if right is not None else seg,
                samples=samples,ticks=[p[0] for p in chain[1:-1]],marked=agreed,hz=12,method='joint camera radar')


def extend(tr,m,cam,rows,live,blocked,*,scores=None,confusion=False):
    n=len(tr['frames'])
    if (len(rows)!=2*n or len(live)!=n or tr['fps']!=6 or m.get('analysis_eligible') is not False
            or ('joint_windows' in m)!=confusion or 'colour_windows' in m):raise ValueError('Different joint timeline')
    paths=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        patches={p[0]:p for p in m.get('replacements',{}).get(i,[])}
        for p in f['team']+m['fills'].get(i,{}).get('team',[]):
            paths[p[0]][i]=patches.get(p[0],p)[1:]
    veto=blocked|{(int(i),p['symbol']) for i,g in m.get('marker_conflicts',{}).items() for p in g}
    cuts=set(m['boundaries'])
    if scores is None:scores=timing(tr,[v[:,:8] for v in rows[1::2]])
    offers=[]
    for k,path in paths.items():
        if not cam.get(k):continue
        for left,start,end,right in holes(path,live,cuts):
            if end-start<1 or end-start>89:continue
            a=left if left is not None else start
            b=right if right is not None else end
            if any((i,k) in veto for i in range(a,b+1)) or not aligned(scores,a,b):continue
            w=solve(k,path,left,start,end,right,cam[k],rows)
            if not w:continue
            if any(distance(xy,other[i])<1.6 for i,xy in w['samples']
                   for other in paths.values() if i in other):continue
            offers.append(w)
    kept=merge(tr,m,offers)
    for w,s in zip(kept,m['spans'][len(m['spans'])-len(kept):],strict=True):
        s['first_fill']=w['samples'][0][0]
        s['last_fill']=w['samples'][-1][0]
    if confusion:
        m['colour_windows']=len(kept)
        m['joint_windows']+=len(kept)
    else:m['joint_windows']=len(kept)
    return kept
