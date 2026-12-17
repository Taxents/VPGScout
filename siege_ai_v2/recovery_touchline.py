"""Distinguish a real ball moving in front of the mini-map from a HUD symbol."""
from math import hypot,dist


def masked(p):
    return 384<=p[0]<=576 and 414<=p[1]<=511


def evidence(rows,t,limits):
    """Fit a short image track through distinct 30 Hz observations near visible boots."""
    i=t*5+2
    best=[]
    for p in rows[i][1]:
        if not masked(p) or p[2]<.67:continue
        samples={i:p}
        for step in (1,-1):
            last=p
            for u in range(i+step,i+5*step,step):
                if not limits[0]<=u<limits[1]:break
                choices=[(dist(q[:2],last[:2])-4*q[2],q) for q in rows[u][1]
                         if q[2]>=.50 and dist(q[:2],last[:2])<=14]
                if not choices:break
                last=min(choices,key=lambda x:x[0])[1]
                samples[u]=last
        if len(samples)<5 or max(x[2] for x in samples.values())<.81:continue
        near=0
        for u,q in samples.items():
            if u%2:continue
            if any(b[3]>=.58 and b[2]>=15 and hypot(b[0]-q[0],1.3*(b[1]-q[1]))<1.10*b[2]
                   for b in rows[u][3] or ()):
                near+=1
        if near<2:continue
        score=sum(q[2] for q in samples.values())+.65*near
        best.append((score,p,len(samples),near))
    if not best:return
    best.sort(key=lambda r:-r[0])
    if len(best)>1 and best[0][0]-best[1][0]<1.4:return
    _,p,n,near=best[0]
    return [*p,n,near]


def detect(scene,rows):
    """Require a moving track on the pitch and reject peaks on the radar ball."""
    out={}
    base={}
    run=[]
    def finish():
        for j,t in enumerate(run):
            group=run[max(0,j-3):j+4]
            near=[v for v in group if abs(v-t)<=5 and dist(base[t][:2],base[v][:2])<=30*abs(v-t)+8]
            if len(near)<3 or not any(abs(t-v)==1 for v in near):continue
            xs=[base[v][0] for v in near]
            ys=[base[v][1] for v in near]
            if hypot(max(xs)-min(xs),max(ys)-min(ys))<6:continue
            out[t]=base[t]
    n=len(rows)//5
    for t in range(n):
        if not scene.live[t] or t in scene.cuts:
            finish()
            run.clear()
        if not scene.live[t]:continue
        bounds=(5*t if not t or t in scene.cuts or not scene.live[t-1] else 5*(t-1),
                5*(t+1) if t+1==n or t+1 in scene.cuts or not scene.live[t+1] else 5*(t+2))
        value=evidence(rows,t,bounds)
        if value is None:continue
        ball=scene.radar_ball[t]
        if ball and hypot(value[0]-396-.75*ball[0],value[1]-424.5-.75*ball[1])<7:continue
        if run and run[-1]<t-3:
            finish()
            run.clear()
        base[t]=value
        run.append(t)
    finish()
    return out


def allow(scene,t,point):
    candidate=(getattr(scene,"touchline_pixels",None) or {}).get(t)
    return candidate is not None and dist(candidate[:2],point[:2])<2
