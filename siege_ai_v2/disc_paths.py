"""Motion through HUD colour fades. Only for replay between observed anchors."""
from collections import defaultdict
from .replay_motion import distance,between
from .trajectory import search,merge,bend
from .marker_witness import timing,aligned


def discs(first,second):
    # The readers see adjacent moments of the same HUD. Their spatial
    # agreement supports a centre, not two independent votes for a name.
    def circles(row):
        return [p for p in row.tolist() if p[2]>=150 and p[2]>max(p[3:6])]
    a,b=circles(first),circles(second)
    out=[]
    for p in a:
        matches=[q for q in b if distance(p,q)<1.25]
        if len(matches)!=1:continue
        q=matches[0]
        if sum(distance(q,r)<1.25 for r in a)!=1:continue
        out.append((p,q))
    return out


def reader(primary,temporal):
    cache={}
    def read(i):
        if i not in cache:cache[i]=discs(primary[2*i+1],temporal[2*i+1])
        return cache[i]
    return read


def bridge(k,a,b,path,occupied,read,cam):
    left,right=path[a],path[b]
    if min(left[3],right[3])<.7 or distance(left,right)>1+1.75*(b-a):return
    if a-1 not in path or b+1 not in path:return
    if path[a-1][2]!=left[2] or path[b+1][2]!=right[2]:return
    first,last=(a,*left[:2],left[3]),(b,*right[:2],right[3])
    pool=defaultdict(list)
    for i in range(a+1,b):
        for p,q in read(i):
            xy=between(p[:2],q[:2],.33)
            if distance(xy,left)>1.2+2*(i-a) or distance(xy,right)>1.2+2*(b-i):continue
            if any(distance(xy,v)<1.8 for v in occupied[i].values()):continue
            if any(r[6]!=k and r[7]>=190 and (r[6] not in occupied[i] or
                   distance(xy,occupied[i][r[6]])<4) for r in (p,q)):continue
            quality=min(p[2],q[2])/255
            pool[i].append((i,*xy,quality))
    chain=search(first,last,pool,6,limit=.84)
    if not chain or len(chain)-2<max(3,.55*(b-a-1)):return
    if bend((a-1,*path[a-1][:2]),first,chain[1])>1.5:return
    if bend(chain[-2],last,(b+1,*path[b+1][:2]))>1.5:return
    pred={a:left[:2]}
    for u,v in zip(chain,chain[1:]):
        for i in range(u[0]+1,v[0]+1):
            pred[i]=between(u[1:3],v[1:3],(i-u[0])/(v[0]-u[0]))
    for i in range(a+1,b):
        xy=pred[i]
        if i in cam and cam[i][2]>=.72 and distance(xy,cam[i])>1.8:return
        if any(distance(xy,v)<1.8 for v in occupied[i].values()):return
        if any(1.6<distance(xy,r[1:])<4 for r in pool[i]):return
    # A distant rival can also connect both ends without coming close
    # to the selected route. Check the full interval for a second route.
    rival={i:[p for p in candidates if distance(p[1:],pred[i])>=1.6]
           for i,candidates in pool.items()}
    if sum(bool(r) for r in rival.values())>=3:
        alternate=search(first,last,rival,6,limit=.84)
        if alternate and len(alternate)-2>=max(3,.55*(b-a-1)):return
    return dict(symbol=k,left=a,right=b,segment=left[2],end_segment=right[2],
        ticks=[v[0] for v in chain[1:-1]],hz=6,samples=[(i,pred[i]) for i in range(a+1,b)],
        method='disc motion')


def recover(tr,m,primary,temporal,live,blocked,cam):
    n=len(tr['frames'])
    if (len(primary)!=2*n or len(temporal)!=2*n or len(live)!=n or tr['fps']!=6 or
        m.get('analysis_eligible') is not False or 'disc_windows' in m):raise ValueError('Different disc timeline')
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        patches={p[0]:p for p in m.get('replacements',{}).get(i,[])}
        for p in f['team']+m['fills'].get(i,{}).get('team',[]):
            paths[p[0]][i]=occupied[i][p[0]]=patches.get(p[0],p)[1:]
    veto=blocked|{(int(i),p['symbol']) for i,g in m.get('marker_conflicts',{}).items() for p in g}
    cuts=set(m['boundaries'])
    scores=[timing(tr,[v[:,:8] for v in rows[1::2]]) for rows in (primary,temporal)]
    read=reader(primary,temporal)
    from .sensor_handoff import handoff
    attempts=[]
    for k,path in paths.items():
        for a,b in zip(path,list(path)[1:]):
            if not 4<=b-a<=48 or a<1 or b+1>=n:continue
            if any(not live[i] or i in cuts or (i,k) in veto for i in range(a-1,b+2)):continue
            if not all(aligned(s,a,b) for s in scores):continue
            w=bridge(k,a,b,path,occupied,read,cam.get(k,{}))
            if not w and cam.get(k):w=handoff(k,a,b,path,occupied,temporal,cam[k])
            if w:attempts.append(w)
    kept=merge(tr,m,attempts)
    for w,s in zip(kept,m['spans'][len(m['spans'])-len(kept):],strict=True):
        if w['method']=='sensor handoff':
            s['shared']=w['shared']
            s['camera_match']=w['marked']
            # The desktop world can omit isolated raw endpoints. Record
            # adjacent colour evidence for a bounded same-segment rejoin.
            k,b=w['symbol'],w['right']
            support=[]
            for i in range(b,min(n,b+7)):
                pos=paths[k].get(i)
                if (not pos or pos[2]!=w['end_segment'] or i in cuts or
                    not live[i] or (i,k) in veto):break
                if any(p[6]==k and p[7]>=205 and distance(p,pos)<1.25
                       for p in temporal[2*i+1].tolist()):support.append(i)
            s['following']=support
            continue
        marks=cam.get(w['symbol'],{})
        votes=[i for i,p in w['samples'] if i in marks and marks[i][2]>=.75 and distance(p,marks[i])<1.25]
        if len(votes)>=3 and max(v-u for u,v in zip([s['left']]+votes,votes+[s['right']]))<=18:
            s['camera_match']=votes
    m['handoff_windows']=sum(w['method']=='sensor handoff' for w in kept)
    m['disc_windows']=len(kept)-m['handoff_windows']
    return kept
