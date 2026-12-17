"""Recover a measured end of a longer unresolved replay gap."""
from .joint_paths import solve,holes
from .camera_curve import observations
from .disc_paths import reader
from .marker_witness import aligned
from .replay_motion import distance
from .short_motion import crossing,independent
from .trajectory import merge


def supported_end(w,path,far,occupied,read,cam):
    k=w['symbol']
    a,b=w['left'],w['right']
    free,fixed=(a,b) if far<a else (b,a)
    if abs(free-far)<4 or b-a<4 or path[fixed][3]<.75:return False
    if len(w['marked'])<3 or free not in w['marked']:return False
    points=dict(w['samples'])
    points[fixed]=path[fixed]
    if distance(points[free],path[far])>1+1.85*abs(free-far):return False
    checks=[]
    for i in range(a,b+1):
        p=points[i]
        if not (13<=p[0]<=210 and 10<=p[1]<=118):return False
        if i>a and distance(p,points[i-1])>2.15:return False
        if i in cam and cam[i][2]>=.7 and distance(p,cam[i])>1.3:return False
        for other,q in occupied[i].items():
            if other==k:continue
            if distance(p,q)<2:return False
            if i>a and other in occupied[i-1] and crossing(points[i-1],p,occupied[i-1][other],q):return False
        pairs=read(i)
        if i==fixed:
            # A nearby teammate can have a perfectly plausible speed. Verify
            # the colour at the measured return before linking its segment.
            near=[(u,v) for u,v in pairs if distance(p,u)<=1 and distance(p,v)<=1.4]
            if len(near)!=1:return False
            u,v=near[0]
            if u[6]!=k or v[6]!=k or min(u[7],v[7])<200:return False
            continue
        if any(v[6]==k and v[7]>=210 and distance(p,v)>2.5
               and distance(points[a],v)<=1.5+2*(i-a) and distance(points[b],v)<=1.5+2*(b-i)
               for pair in pairs for v in pair):return False
        close=[(u,v) for u,v in pairs if distance(p,u)<=1.25 and distance(p,v)<=1.5]
        if len(close)==1:
            u,v=close[0]
            if u[6]==v[6]==k and min(u[7],v[7])>=110 and max(u[7],v[7])>=178:
                checks.append(i)
    if free not in checks or len(checks)<max(2,.35*(b-a)):return False
    w['paired_checks']=checks
    return True


def recover(tr,m,live,blocked,cam,primary,temporal,scores):
    n=len(tr['frames'])
    if (len(primary)!=2*n or len(temporal)!=2*n or len(live)!=n or tr['fps']!=6
            or m.get('analysis_eligible') is not False or 'partial_windows' in m):
        raise ValueError('Different partial timeline')
    paths,occupied,veto=observations(tr,m,blocked)
    cuts=set(m['boundaries'])
    read=reader(primary,temporal)
    offers=[]
    for slot in tr['slots']:
        k=slot.get('symbol')
        if not k or slot['role']=='GK' or not cam.get(k):continue
        path=paths[k]
        for a,start,end,b in holes(path,live,cuts):
            if a is None or b is None or not 9<=b-a<=90:continue
            if any((i,k) in veto for i in range(a,b+1)):continue
            candidates=[]
            for l,r,far in ((a,None,b),(None,b,a)):
                w=solve(k,path,l,start,end,r,cam[k],temporal)
                if not w or not aligned(scores,w['left'],w['right']):continue
                if supported_end(w,path,far,occupied,read,cam[k]):candidates.append(w)
            if len(candidates)==1:offers.extend(candidates)
    # Reserve both ends during the continuous crossing test only.
    edges={k:dict(p) for k,p in paths.items()}
    for w in offers:
        for i,p in w['samples']:edges[w['symbol']][i]=p
    interior=[dict(w,samples=[(i,p) for i,p in w['samples'] if w['left']<i<w['right']],idx=j)
              for j,w in enumerate(offers)]
    accepted=[offers[w['idx']] for w in independent(interior,edges)]
    offset=len(m['spans'])
    kept=merge(tr,m,accepted)
    for w,s in zip(kept,m['spans'][offset:],strict=True):
        s.update(first_fill=w['samples'][0][0],last_fill=w['samples'][-1][0],paired_checks=w['paired_checks'])
    m['partial_windows']=len(kept)
    return kept
