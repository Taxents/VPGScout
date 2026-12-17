"""Join a run of overhead marker readings to a run of temporal radar sightings."""
from .replay_motion import distance,between
from .trajectory import search


def handoff(k,a,b,path,occupied,rows,cam):
    left,right=path[a],path[b]
    if b-a<7 or min(left[3],right[3])<.62 or distance(left,right)>1+1.75*(b-a):return
    first,last=(a,*left[:2],left[3]),(b,*right[:2],right[3])
    pool={}
    shared=[]
    for i in range(a+1,b):
        mark=cam.get(i)
        radar=[(i,x,y,q/255) for x,y,s,o,v,r,c,q,*_ in rows[2*i+1].tolist()
            if c==k and q>=180 and s>max(o,v,r) and distance(left,(x,y))<=1.2+2*(i-a)
            and distance(right,(x,y))<=1.2+2*(b-i)]
        if mark and mark[2]>=.65:
            if mark[2]>=.73 and sum(distance(p[1:],mark)<=1.25 for p in radar)==1:
                shared.append(i)
            pool[i]=[(i,*mark)]
        else:
            pool[i]=radar
    if not shared:return
    chain=search(first,last,pool,6,limit=1.17)
    if not chain or len(chain)-2<.68*(b-a-1):return
    marked=[i for i,*_ in chain[1:-1] if i in cam and cam[i][2]>=.65]
    radar=[i for i,*_ in chain[1:-1] if i not in marked or i in shared]
    if len(marked)<3 or len(radar)<3:return
    if not set(shared).intersection(marked):return
    samples=[]
    for u,v in zip(chain,chain[1:]):
        if v[0]-u[0]>4:
            if (v[0]-u[0]>7 or u[0] not in marked or v[0] not in marked or
                len(shared)<2 or distance(u[1:],v[1:])>1.1*(v[0]-u[0])):return
        for i in range(u[0]+1,min(b,v[0]+1)):
            p=between(u[1:3],v[1:3],(i-u[0])/(v[0]-u[0]))
            if i in cam and cam[i][2]>=.7 and distance(p,cam[i])>1.6:return
            if any(distance(p,r)<1.8 for r in occupied[i].values()):return
            if any(1.6<distance(p,q[1:])<4 and q[3]>=.8 for q in pool[i]):return
            samples.append((i,p))
    return dict(symbol=k,left=a,right=b,segment=left[2],end_segment=right[2],ticks=[v[0] for v in chain[1:-1]],
                hz=6,samples=samples,marked=marked,shared=shared,method='sensor handoff')
