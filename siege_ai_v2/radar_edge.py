"""One-sided replay recovery from paired disc observations. No extrapolation."""
from .camera_curve import observations
from .disc_paths import reader
from .joint_paths import holes
from .marker_witness import aligned
from .replay_motion import between,distance
from .short_motion import crossing,independent
from .trajectory import merge


def follow(k,fixed,stop,path,occupied,read,cam):
    edge=path[fixed]
    if edge[3]<.75 or abs(stop-fixed)<3:return
    step=1 if stop>fixed else -1
    def colour(pair):
        u,v=pair
        return u[6]==v[6]==k and min(u[7],v[7])>=110 and max(u[7],v[7])>=200
    nearby=[pair for pair in read(fixed) if distance(pair[0],edge)<=1.1]
    if len(nearby)!=1 or not colour(nearby[0]) or min(p[7] for p in nearby[0])<190:return
    measured={fixed:edge[:2]}
    prev=fixed
    for i in range(fixed+step,stop+step,step):
        delta=abs(i-prev)
        if delta>2 or abs(i-fixed)>24:break
        pairs=read(i)
        options=[(u,v) for u,v in pairs if distance(u,measured[prev])<=.45+1.85*delta]
        matches=[p for p in options if colour(p)]
        if len(matches)>1:break
        if not matches:
            if any(v[6]==k and v[7]>=190 for p in options for v in p):break
            continue
        u,v=matches[0]
        if any(other is not u and distance(other,u)<2.1 for other,_ in pairs):break
        point=u[:2]
        if not 13<=point[0]<=210 or not 10<=point[1]<=118:break
        if distance(point,measured[prev])>2.05*delta:break
        measured[i]=point
        prev=i
    a,b=min(measured),max(measured)
    if b-a<3 or len(measured)-1<max(3,.8*(b-a)):return
    points={i:measured[i] if i in measured else between(measured[i-1],measured[i+1],.5) for i in range(a,b+1)}
    for i,p in points.items():
        if any(v[6]==k and v[7]>=200 and distance(p,v)>2 and distance(v,edge)<=1.1+2*abs(i-fixed)
               for pair in read(i) for v in pair):return
        if i in cam and cam[i][2]>=.7 and distance(cam[i],p)>1.5:return
        if a<i<b and distance(p,between(points[i-1],points[i+1],.5))>1.05:return
        for other,q in occupied[i].items():
            if other==k:continue
            if distance(p,q)<2:return
            if i>a and other in occupied[i-1] and crossing(points[i-1],p,occupied[i-1][other],q):return
    ticks=sorted(set(measured)-{fixed})
    return dict(symbol=k,left=a,right=b,segment=edge[2],end_segment=edge[2],
                method='paired radar edge',ticks=ticks,hz=6,
                samples=[(i,p) for i,p in points.items() if i!=fixed])


def recover(tr,m,live,blocked,cam,primary,temporal,scores):
    n=len(tr['frames'])
    if (len(primary)!=2*n or len(temporal)!=2*n or len(live)!=n or tr['fps']!=6
            or m.get('analysis_eligible') is not False or 'edge_windows' in m):
        raise ValueError('Different edge timeline')
    paths,occupied,veto=observations(tr,m,blocked)
    read=reader(primary,temporal)
    cuts=set(m['boundaries'])
    # Older saved reports can predate reset detection. Never extend a
    # marker through a team relocation, even when the camera stayed live.
    from .radar_resets import relocations
    for reset in relocations(dict(paired=primary),live,cuts,tr['fps']):
        cuts.update((reset['first'],reset['return_frame']))
    offers=[]
    for slot in tr['slots']:
        k=slot.get('symbol')
        if not k or slot['role']=='GK':continue
        path=paths[k]
        for l,start,end,r in holes(path,live,cuts):
            if (l is None)==(r is None) or end-start<2:continue
            fixed,stop=(l,end) if r is None else (r,start)
            w=follow(k,fixed,stop,path,occupied,read,cam.get(k,{}))
            if not w or not aligned(scores,w['left'],w['right']):continue
            if any((i,k) in veto for i in range(w['left'],w['right']+1)):continue
            offers.append(w)
    offset=len(m['spans'])
    edges={k:dict(path) for k,path in paths.items()}
    for w in offers:
        edges[w['symbol']].update(w['samples'])
    interior=[dict(w,idx=j,samples=[(i,p) for i,p in w['samples'] if w['left']<i<w['right']])
              for j,w in enumerate(offers)]
    kept=merge(tr,m,[offers[w['idx']] for w in independent(interior,edges)])
    for w,s in zip(kept,m['spans'][offset:],strict=True):
        s.update(first_fill=w['samples'][0][0],last_fill=w['samples'][-1][0])
    m['edge_windows']=len(kept)
    return kept
