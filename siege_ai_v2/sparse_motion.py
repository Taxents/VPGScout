"""Intermittent colour cues. Solve on staggered frames, check on regular ones."""
from collections import defaultdict
from .trajectory import search,bend,merge
from .replay_motion import distance,between
from .marker_witness import timing,aligned


def solve(k,a,b,path,occupied,temporal,cam):
    left,right=path[a],path[b]
    if min(left[3],right[3])<.6 or distance(left,right)>1+1.86*(b-a):return
    if a-1 not in path or b+1 not in path:return
    if path[a-1][2]!=left[2] or path[b+1][2]!=right[2]:return
    first,last=(4*a,*left[:2],left[3]),(4*b,*right[:2],right[3])
    pool=defaultdict(list)
    for j in range(2*a+1,2*b+1):
        for p in temporal[j].tolist():
            if p[6]!=k or p[7]<112 or p[2]<=max(p[3:6]):continue
            if any(distance(p,q)<1.5 for c,q in occupied[j//2].items() if c!=k):continue
            pool[2*j-1].append((2*j-1,*p[:2],p[7]/255))
    chain=search(first,last,pool,24,limit=1.1)
    if not chain or len(chain)-2<max(4,.62*(b-a)):return
    solid=[first]+[p for p in chain[1:-1] if p[3]>=.74]+[last]
    if len(solid)<5 or any(v[0]-u[0]>30 for u,v in zip(solid,solid[1:])):return
    if bend((4*a-4,*path[a-1][:2]),first,chain[1])>1.45:return
    if bend(chain[-2],last,(4*b+4,*path[b+1][:2]))>1.45:return
    pred={}
    for u,v in zip(chain,chain[1:]):
        for j in range(u[0]+1,v[0]+1):
            pred[j]=between(u[1:3],v[1:3],(j-u[0])/(v[0]-u[0]))
    for i in range(a+1,b):
        xy=pred[4*i]
        if i in cam and cam[i][2]>=.72 and distance(xy,cam[i])>1.8:return
        if any(distance(xy,v)<1.8 for v in occupied[i].values()):return
    # Look for a different colour-consistent route, including routes diverging
    # for only part of a crossing.
    # Re-solve around any pair of nearby competing observations. Random
    # pitch artefacts cannot object unless they also connect both anchors.
    rival=[p for j,rows in pool.items() for p in rows
           if p[3]>=.72 and distance(p[1:],pred[j])>=1.8
           and distance(p[1:],left)<=1.2+.5*(j-first[0])
           and distance(p[1:],right)<=1.2+.5*(last[0]-j)]
    checked=set()
    for j,q in enumerate(rival):
        if not any(0<q[0]-v[0]<=10 and distance(q[1:],v[1:])<1+.48*(q[0]-v[0])
                   for v in rival[:j]):continue
        if q[0]//6 in checked:continue
        checked.add(q[0]//6)
        alternate={h:[p for p in seq if abs(h-q[0])>7 or distance(p[1:],pred[h])>=1.8]
                   for h,seq in pool.items()}
        other=search(first,last,alternate,24,limit=1.1)
        if other and len(other)>=len(chain)-3 and sum(
                distance(p[1:],pred[p[0]])>=1.8 for p in other[1:-1])>=2:return
    return dict(symbol=k,left=a,right=b,segment=left[2],end_segment=right[2],
        ticks=[v[0] for v in chain[1:-1]],hz=24,samples=[(i,pred[4*i]) for i in range(a+1,b)],
        method='sparse colour motion')


def check(w,primary):
    hits=[]
    k=w['symbol']
    for i,xy in w['samples']:
        row=primary[2*i+1].tolist()
        if any(p[6]!=k and p[7]>=195 and distance(xy,p)<1.35 for p in row):return
        dots=[p for p in row if p[6]==k and p[7]>=140 and p[2]>max(p[3:6])]
        if len(dots)!=1:continue
        d=distance(dots[0],xy)
        if d<1.35:hits.append(i)
        elif dots[0][7]>=210 and d>2:return
    return hits


def candidates(tr,m,primary,temporal,live,blocked,cam):
    n=len(tr['frames'])
    if (len(primary)!=2*n or len(temporal)!=2*n or len(live)!=n or tr['fps']!=6 or
        m.get('analysis_eligible') is not False):raise ValueError('Different sparse timeline')
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        patches={p[0]:p for p in m.get('replacements',{}).get(i,[])}
        for p in f['team']+m['fills'].get(i,{}).get('team',[]):
            paths[p[0]][i]=occupied[i][p[0]]=patches.get(p[0],p)[1:]
    veto=blocked|{(int(i),p['symbol']) for i,g in m.get('marker_conflicts',{}).items() for p in g}
    cuts=set(m['boundaries'])
    scores=[timing(tr,[v[:,:8] for v in rows[1::2]]) for rows in (primary,temporal)]
    for k,path in paths.items():
        for a,b in zip(path,list(path)[1:]):
            if not 4<=b-a<=54 or a<1 or b+1>=n:continue
            if any(not live[i] or i in cuts or (i,k) in veto for i in range(a-1,b+2)):continue
            if not all(aligned(s,a,b) for s in scores):continue
            w=solve(k,a,b,path,occupied,temporal,cam.get(k,{}))
            if w:yield w,check(w,primary)


def recover(tr,m,primary,temporal,live,blocked,cam):
    if 'sparse_windows' in m:raise ValueError('Repeated sparse recovery')
    attempts=[]
    for w,hits in candidates(tr,m,primary,temporal,live,blocked,cam):
        if not hits:continue
        marks=cam.get(w['symbol'],{})
        camera=[i for i,xy in w['samples'] if i in marks and marks[i][2]>=.72 and distance(xy,marks[i])<=1.35]
        a,b=w['left'],w['right']
        votes=sorted(set(camera+hits))
        if len(hits)<2 or len(votes)<max(3,(b-a)*.30):continue
        if b-a>24 and len(camera)<3:continue
        if any(v-u>12 for u,v in zip([a]+votes,votes+[b])):continue
        w.update(marked=votes,regular=hits,camera_checks=camera)
        attempts.append(w)
    kept=merge(tr,m,attempts)
    for w,s in zip(kept,m['spans'][len(m['spans'])-len(kept):],strict=True):
        s.update(regular=w['regular'],camera_checks=w['camera_checks'])
    m['sparse_windows']=len(kept)
    return kept
