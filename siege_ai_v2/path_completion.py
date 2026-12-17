"""Reconstruct missing passages as units. Never change direct player/ball evidence."""
from bisect import bisect_left
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .replay_motion import distance,between

SCALE=np.array([105/194,68/106])
DIRECT=(1,3,4)


def gaps(lo,hi,missing):
    start=None
    for t in range(lo,hi+1):
        if t<hi and missing(t):
            if start is None:start=t
        elif start is not None:
            yield start,t
            start=None


def field_shift(frames,key,j,a,t):
    """Estimate translation from the nearest neighbours seen at both times."""
    peers=[]
    p=frames[a][key][j][1:3]
    for k,(u,v) in enumerate(zip(frames[a][key],frames[t][key])):
        if k==j or u[3] not in DIRECT or v[3] not in DIRECT:continue
        d=distance(p,u[1:3])
        if d<=40 and distance(u[1:3],v[1:3])<=1.8*abs(a-t):
            peers.append((d,k,np.subtract(v[1:3],u[1:3])))
    near=sorted(peers)[:6]
    if len(near)<3:return None
    moves=np.array([m for _,_,m in near])
    delta=np.median(moves,axis=0)
    err=np.linalg.norm((moves-delta)*SCALE,axis=1)
    keep=err<2.8
    if sum(keep)<3 or np.median(err)>2: return None
    v=np.add(p,np.median(moves[keep],axis=0))
    if not (12<=v[0]<=211 and 8<=v[1]<=119):return None
    if any(k!=j and q[3] in DIRECT and distance(v,q[1:3])<1.25
           for k,q in enumerate(frames[t][key])):return None
    return v.round(3).tolist(),[k for (_,k,_),ok in zip(near,keep) if ok]


def separation(frames,key,j,a,b,xy):
    """Choose the smallest smooth lateral offset clearing teammates."""
    u=np.arange(1,b-a)/(b-a)
    line=xy(a)+np.outer(u,np.subtract(xy(b),xy(a)))
    others=np.array([[p[1:3] if p[3]!=7 else [-100,-100]
                      for k,p in enumerate(frames[t][key]) if k!=j] for t in range(a+1,b)])
    def clear(path):
        return np.min(np.linalg.norm((path[:,None,:]-others)*SCALE,axis=2))>=.55
    if clear(line):return {}
    for radius in (.4,.8,1.2,1.6):
        for theta in np.arange(8)*np.pi/4:
            shift=radius*np.array([np.cos(theta),np.sin(theta)])/SCALE
            path=line+np.outer(np.sin(np.pi*u),shift)
            if np.any(path<[12,8]) or np.any(path>[211,119]) or not clear(path):continue
            if max(np.linalg.norm(np.diff(np.vstack([xy(a),path,xy(b)]),axis=0)*SCALE,axis=1))>2.4:continue
            return {t:v for t,v in enumerate(path.round(3).tolist(),a+1)}
    return None


def bridge(frames,lo,hi,key,j,points,stats):
    """Only join direct observations. Preserve weak edge forecasts if rejected."""
    ball=key=='ball'
    offset=0 if ball else 1
    anchors=[t for t in range(lo,hi) if points(t)[offset+2] in DIRECT]
    for a,b in zip(anchors,anchors[1:]):
        if not (2<=b-a<=(48 if ball else 54)):continue
        if not any(points(t)[offset+2]==7 for t in range(a+1,b)):continue
        if any(points(t)[offset+2] in (2,5) or frames[t].get('restart') for t in range(a+1,b)):continue
        xy=lambda t:points(t)[offset:offset+2]
        travel=distance(xy(a),xy(b))
        if travel>(2.4 if ball else 1.65)*(b-a):continue
        if ball and (travel>22 or b-a>40):continue
        if ball and a>lo and b+1<hi and any(
                min(sign*(xy(a)[1]-xy(a-1)[1]),sign*(xy(b)[1]-xy(b+1)[1]))>1.3
                for sign in (-1,1)):continue
        # A long disappearance over a blind field is not evidence of travel.
        visible=sum(sum(p[3] in DIRECT for k in ('team','other') for p in frames[t][k])>=10
                    for t in range(a+1,b))
        if visible<.72*(b-a-1):continue
        if ball:
            # Demand a nearby participant at both ends and throughout slow play.
            def close(t):
                pos=between(xy(a),xy(b),(t-a)/(b-a))
                return min((distance(pos,p[1:3]) for k in ('team','other')
                            for p in frames[t][k] if p[3] in DIRECT),default=100)
            if max(close(a),close(b))>4 or sum(close(t)<6 for t in range(a,b+1))<.6*(b-a):continue
        adjusted={} if ball else separation(frames,key,j,a,b,xy)
        if adjusted is None:continue
        for t in range(a+1,b):
            p=points(t)
            loc=adjusted.get(t,between(xy(a),xy(b),(t-a)/(b-a)))
            if adjusted:frames[t].setdefault('curve',{}).setdefault(key,[]).append(j)
            p[offset:offset+3]=[*loc,5]
            if ball:frames[t]['supports'][key]=[a,b]
            else:frames[t]['supports'][key][str(p[0])]=[a,b]
            stats[key+'_extended']+=1


def edge_motion(frames,key,j,lo,hi,points,stats):
    direct=[i for i in range(lo,hi) if points(i)[3] in DIRECT]
    if not direct:return
    if frames[lo].get('restart',[None])[0]=='kickoff':
        restart_prefix(frames,key,j,lo,hi,points,direct,stats)
    for a,step,end in ((direct[0],-1,lo-1),(direct[-1],1,hi)):
        for t in range(a+step,end,step):
            if abs(a-t)>18:break
            p=points(t)
            if p[3]!=7:continue
            move=field_shift(frames,key,j,a,t)
            if not move:continue
            v,peers=move
            if any(lo<=u<hi and points(u)[3]!=7 and distance(v,points(u)[1:3])>2.4
                   for u in (t-1,t+1)):continue
            p[1:4]=[*v,6]
            frames[t]['supports'][key][str(p[0])]=[a]
            frames[t].setdefault('unit_motion',{}).setdefault(key,{})[str(j)]=peers
            stats[key+'_unit']+=1


def restart_prefix(frames,key,j,lo,hi,points,direct,stats):
    """Back-project a stationary setup only from the same player's first sightings."""
    end=next((i for i in range(lo,hi) if frames[i].get('restart',[None])[0]!='kickoff'),hi)
    if end==hi or len(direct)<4:return
    history=direct[:4]
    a=history[0]
    if history[-1]-a>5 or a-lo>48:return
    p=points(a)[1:3]
    if max(distance(p,points(i)[1:3]) for i in history)>2.4:return
    keeper=min(distance(p,(x,64)) for x in (14,208))<6
    if a-end>(15 if keeper else 4):return
    direction=1 if p[0]>111 else -1
    for t in range(a-1,lo-1,-1):
        q=points(t)
        if q[3]!=7:continue
        if t>=end and not keeper:continue
        visible=[v for v in frames[t][key] if v[3] in DIRECT]
        if sum((v[1]-111)*direction>0 for v in visible)<3:continue
        if any(distance(v[1:3],p)<2 for v in visible):continue
        if not keeper:
            if not frames[t].get('transform') or abs(p[0]-111)<12:continue
            # At least three directly seen teammates stayed in place.
            if sum(u[3] in DIRECT and v[3] in DIRECT and distance(u[1:3],v[1:3])<2
                   for u,v in zip(frames[t][key],frames[a][key]))<3:continue
        if any(lo<=u<hi and points(u)[3]!=7 and distance(p,points(u)[1:3])>2.4
               for u in (t-1,t+1)):continue
        q[1:4]=[*p,6]
        frames[t]['supports'][key][str(q[0])]=history
        frames[t].setdefault('setup_player',{}).setdefault(key,{})[str(j)]=[lo,end,keeper]
        stats[key+'_setup']+=1


def prior(frames,key,lo,hi,full):
    """Register nearby complete formations to anonymous slots for blind shots."""
    if not full:return {}
    index=bisect_left(full,lo)
    choices=full[max(0,index-1):index+1]
    result={}
    for t in choices:
        if lo<=t<hi or min(abs(t-lo),abs(t-hi+1))>72:continue
        if not all(frames[i]['live'] for i in range(min(t,lo),max(t+1,hi))):continue
        row=frames[t][key]
        base=frames[lo if t<lo else hi-1][key]
        cost=cdist(np.array([p[1:3] for p in base])*SCALE,np.array([p[1:3] for p in row])*SCALE)
        _,order=linear_sum_assignment(cost)
        result[t]=[row[i][1:3] for i in order]
    return result


def reachable_edges(frames,lo,hi,key,j,points,stats):
    """Withdraw conflicting one-sided forecasts before joining weak guides.

    Two forecasts can each agree with their own anchor while leaving too
    little time to traverse the blind interval. Keep the largest feasible
    set of adjacent forecasts. Never relax a detection or a two-sided bridge.
    """
    def unknown(t):return points(t)[3]==7
    def feasible(a,b):
        return a<lo or b>=hi or distance(points(a)[1:3],points(b)[1:3])<=2.85*(b-a)
    for l,h in list(gaps(lo,hi,unknown)):
        a,b=l-1,h
        if feasible(a,b):continue
        left,right=a,b
        while left>=lo and points(left)[3] in (6,7):left-=1
        while right<hi and points(right)[3] in (6,7):right+=1
        for width in range(1,a-left+right-b+1):
            choices=[]
            for n in range(max(0,width-right+b),min(width,a-left)+1):
                u,v=a-n,b+width-n
                if (u>=lo and unknown(u)) or (v<hi and unknown(v)):continue
                if feasible(u,v):choices.append((abs(2*n-width),u,v))
            if not choices:continue
            _,u,v=min(choices)
            for t in range(u+1,v):
                p=points(t)
                if p[3]!=6:continue
                frames[t].setdefault('withdrawn_forecasts',{}).setdefault(key,{})[str(j)]=p[1:3]
                p[3]=7
                stats['withdrawn_forecasts']+=1
            break


def estimate(frames,lo,hi,key,j,points,nearby,stats):
    """Continuous display hypothesis. Retain the unknown flag and original provenance."""
    ball=key=='ball'
    o=0 if ball else 1
    limit=7.35 if ball else 2.85
    xy=lambda t:points(t)[o:o+2]
    for l,h in gaps(lo,hi,lambda t:points(t)[o+2]==7):
        nodes={t:xy(t) for t in (l-1,h) if lo<=t<hi}
        if not nodes and not ball:
            nodes={t:r[j] for t,r in nearby.items()}
        if len(nodes)==2:
            a,b=sorted(nodes)
            path=[between(nodes[a],nodes[b],(t-a)/(b-a)) for t in range(l,h)]
            method='two-sided'
        elif nodes:
            a=next(iter(nodes))
            step=1 if a<l else -1
            prev=a-step
            v=np.zeros(2)
            if lo<=prev<hi and points(prev)[o+2]!=7:
                v=np.subtract(nodes[a],xy(prev))
            # Exponentially damp velocity as the observation ages.
            path=[np.clip(nodes[a]+v*2*(1-.5**abs(t-a)),[12,8],[211,119]).round(3).tolist()
                  for t in range(l,h)]
            method='damped'
        else:
            path=[xy(t) for t in range(l,h)]
            method='reference'
        seq=([xy(l-1)] if l>lo else [])+path+([xy(h)] if h<hi else [])
        if any(distance(p,q)>limit for p,q in zip(seq,seq[1:])):
            path=[xy(t) for t in range(l,h)]
            method='reference'
        for t,v in enumerate(path,l):
            points(t)[o:o+2]=v
            frames[t].setdefault('uncertain_paths',{}).setdefault(key,{})[str(j)]=[method,*sorted(nodes)]
            stats['uncertain_'+method]+=1


def refine(frames,stats,shots):
    for key in ('team','other','ball'):
        ball=key=='ball'
        full=[] if ball else [t for t,f in enumerate(frames) if f['live'] and len(f[key])==11
                             and all(p[3]<5 for p in f[key])]
        for lo,hi in shots(frames,ball):
            if not frames[lo][key]:continue
            nearby={} if ball else prior(frames,key,lo,hi,full)
            for j in range(1 if ball else 11):
                def points(t):
                    return frames[t][key] if ball else frames[t][key][j]
                if not any(points(t)[2 if ball else 3]==7 for t in range(lo,hi)):continue
                bridge(frames,lo,hi,key,j,points,stats)
                if not ball:
                    edge_motion(frames,key,j,lo,hi,points,stats)
                    reachable_edges(frames,lo,hi,key,j,points,stats)
                estimate(frames,lo,hi,key,j,points,nearby,stats)
