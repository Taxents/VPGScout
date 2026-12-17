"""Motion-aware ball candidate scoring, viewing rays and flight hypotheses."""
import math
from collections import Counter
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.spatial.distance import cdist
from .state_geometry import ORIGIN,METRES,subpose,triangulate
from .continuous_replay import shots
from .replay_motion import distance,between



def supported_run(fs,raw,imp,stats):
    """Recover a run beside a moving player from repeated image peaks.
    Neither the player nor the track is credited with a touch.
    """
    for lo,hi in shots(fs,True):
        i=lo
        while i<hi:
            if fs[i]['ball'][2]!=7:i+=1;continue
            a=i
            while i<hi and fs[i]['ball'][2]==7:i+=1
            if i-a<5:continue
            options=[]
            for j in range(22):
                reads={}
                for t in range(a,i):
                    xy=imp.x[t,j]
                    if not np.isfinite(xy).all() or fs[t].get('air_projection'):continue
                    points=[]
                    for v in range(5*t,5*t+5):
                        best=None
                        for x,y,q,p in raw.get(v,()):
                            g=np.array([x,y])
                            if q<.55 or np.linalg.norm(g-xy)>2.35 or not inside(g):continue
                            if np.linalg.norm(SPOTS-g,axis=1).min()<1.8:continue
                            if min(np.linalg.norm(g-[u,w]) for u in (0,105) for w in (30.34,37.66))<1.4:continue
                            score=q+.25*p-.1*np.linalg.norm(g-xy)
                            if best is None or score>best[0]:best=(score,g,q)
                        if best:points.append(best)
                    if len(points)<2:continue
                    centre=np.median([p for s,p,q in points],axis=0)
                    if max(np.linalg.norm(centre-p) for s,p,q in points)>1.65:continue
                    reads[t]=(centre,float(np.mean([q for s,p,q in points])),len(points))
                if len(reads)<4:continue
                ticks=sorted(reads)
                if sum(q>.82 for p,q,n in reads.values())<2:continue
                if max(np.diff(ticks))>6 or ticks[-1]-ticks[0]<4:continue
                if max(np.linalg.norm(imp.x[t,j]-imp.x[ticks[0],j]) for t in ticks)<1.25:continue
                if not np.isfinite(imp.x[ticks[0]:ticks[-1]+1,j]).all():continue
                score=sum(q*n for p,q,n in reads.values())
                options.append((score,j,reads))
            options.sort(reverse=True,key=lambda z:z[0])
            if not options or len(options)>1 and options[0][0]<1.25*options[1][0]:continue
            _,j,reads=options[0]
            ticks=sorted(reads)
            start,end=ticks[0],ticks[-1]
            path={}
            for t in range(start,end+1):
                p=imp.x[t,j]
                if t in reads:p=.8*reads[t][0]+.2*p
                else:
                    l=max(k for k in ticks if k<t);r=min(k for k in ticks if k>t)
                    p=.5*p+.5*(reads[l][0]*(r-t)+reads[r][0]*(t-l))/(r-l)
                path[t]=(p/METRES+ORIGIN).round(3).tolist()
            # Preserve established observations. Blend the uncredited guide
            # to the next reading so it cannot jump at the end of the run.
            if start!=lo and distance(path[start],fs[start-1]['ball'])>7.38:continue
            if end+1<hi and distance(path[end],fs[end+1]['ball'])>7.38:
                if i>=hi or i-end>5 or distance(path[end],fs[i]['ball'])>5.8*(i-end):continue
                for t in range(end+1,i):path[t]=between(path[end],fs[i]['ball'][:2],(t-end)/(i-end))
            if any(distance(path[t],path[t-1])>6 for t in path if t>start):continue
            evidence=[[t,*q.round(3).tolist(),round(score,3),n] for t,(q,score,n) in reads.items()]
            for t,p in path.items():
                f=fs[t]
                if t>end:
                    f['uncertain_ball']=f['ball'][:]
                    f['ball']=[*p,7]
                    continue
                f.setdefault('reconstruction',{})['22']=dict(method='carry',anchors=[[u,22] for u in ticks],
                      evidence=evidence,slot=j,previous=f['ball'])
                f['ball']=[*p,6]
                f['supports']['ball']=ticks
                stats['carry']+=1



def contact_gaps(fs,raw,imp,stats):
    """Short multi-hypothesis reconstruction around a suspected contact.

    A stop flag vetoes the usual straight-line bridge. Retain the flag and
    require nearby direct feet or a corroborating temporal image track.
    """
    for lo,hi in shots(fs):
        for a in range(lo,hi-2):
            if fs[a]['ball'][2] not in (1,3,4) or fs[a+1]['ball'][2]!=7:continue
            b=next((i for i in range(a+2,min(hi,a+5)) if fs[i]['ball'][2] in (1,3,4)),None)
            if b is None or any(fs[i]['ball'][2]!=7 for i in range(a+1,b)):continue
            if not any(fs[i].get('stop') for i in range(a,b+1)):continue
            start=imp.x[a,22];finish=imp.x[b,22]
            if np.linalg.norm(finish-start)>min(7,3.8*(b-a)):continue
            options=[]
            for t in range(a+1,b):
                u=(t-a)/(b-a)
                centre=(1-u)*start+u*finish
                points=[]
                for x,y,q,p in raw.get(5*t+2,()):
                    if q>.45 and np.linalg.norm([x,y]-centre)<2.2:
                        points.append((.6*q+.4*p,np.array([x,y]),'image'))
                for k,foot in enumerate(imp.x[t,:22]):
                    if np.linalg.norm(foot-centre)<1.9:
                        points.append((.5,foot,'body'))
                if not points:break
                score,p,source=max(points,key=lambda z:z[0]-.2*np.linalg.norm(z[1]-centre))
                options.append((centre*.4+p*.6,source))
            if len(options)!=b-a-1:continue
            path=np.vstack([start,*[p for p,k in options],finish])
            if np.max(np.linalg.norm(np.diff(path,axis=0),axis=1))>5:continue
            for t,(p,source) in enumerate(options,a+1):
                f=fs[t]
                f.setdefault('reconstruction',{})['22']=dict(method='challenge',mode=source,anchors=[[a,22],[b,22]],previous=f['ball'])
                f['ball']=[*(p/METRES+ORIGIN).round(3).tolist(),6]
                f['supports']['ball']=[a,b]
                stats['challenge']+=1



def held_restart(fs,rows,cams,stats):
    """Infer a boundary hold from persistent feet and two ball sightings at release."""
    for lo,hi in shots(fs,True):
        if hi-lo<10 or fs[lo]['ball'][2]!=7:continue
        observed=[t for t in range(lo,min(lo+36,hi)) if fs[t]['ball'][2] in (1,3,4)]
        if len(observed)<2:continue
        a,b=observed[:2]
        if a-lo<6 or b-a>4 or distance(fs[a]['ball'],fs[b]['ball'])>1.8:continue
        target=(np.array(fs[a]['ball'][:2])-ORIGIN)*METRES
        edge=0 if target[1]<34 else 68
        if abs(target[1]-edge)>4:continue
        feet={}
        for t in range(lo,b+1):
            if t not in cams:continue
            u=t*5+2-t%2
            for body in rows[u][3] or ():
                if body[3]<.4 or not 30<body[0]<930:continue
                q=cams[t].ground(body[:2])
                if abs(q[1]-edge)>1.65 or abs(q[0]-target[0])>3:continue
                feet[t]=float(q[0])
        if len(feet)<max(6,.5*(a-lo)) or min(feet)>lo+4 or max(feet)<a-2 or np.std(list(feet.values()))>1.35:continue
        xy=(np.array([np.median(list(feet.values())),edge])/METRES+ORIGIN).round(3).tolist()
        for t in range(lo,a):
            f=fs[t]
            if f['ball'][2]!=7:continue
            f.setdefault('reconstruction',{})['22']=dict(method='boundary',ticks=sorted(feet),
                    anchors=[[a,22],[b,22]],previous=f['ball'])
            f['ball']=[*xy,6]
            f['supports']['ball']=[a,b]
            stats['boundary']+=1

SPOTS=np.array([[11,34],[52.5,34],[94,34]])
EMPTY=np.empty((0,3))


def candidates(rows,cams,fs):
    # Detect persistent screen overlays independently of pitch coordinates.
    counts=Counter((round(x/4),round(y/4)) for _,peaks,*_ in rows for x,y,q in peaks if q>.4)
    valid={}
    for i,(_,peaks,*_) in enumerate(rows):
        t=i//5
        if t not in cams:continue
        edge=fs[t].get('touchline_pixel')
        accepted=[[x,y,q] for x,y,q in peaks if 53<y<513 and 15<x<945
                  and (not (384<x<576 and y>414) or edge and
                       (x-edge[0])**2+(y-edge[1])**2<=(2+14*abs(i%5-2))**2)
                  and not (x>708 and y<120)
                  and counts[round(x/4),round(y/4)]<max(45,len(rows)*.025)]
        if not accepted:continue
        c=subpose(cams,fs,t,i%5-2)
        xy=c.ground(np.array(accepted)[:,:2])
        valid[i]=np.column_stack([xy,np.array(accepted)[:,2]])
    return valid


def rank(rows,cams,fs,stats):
    # Cross-fitted logistic temporal head over the detector peaks in 11 frames.
    # Training labels come only from radar, never from replay forecasts.
    raw=candidates(rows,cams,fs)
    records=[];design=[];truth=[];ticks=[]
    bounds=np.cumsum([f['cut'] or not f['live'] or f.get('stop',False) for f in fs])
    for i,hits in raw.items():
        t=i//5
        n=len(hits)
        persist=np.zeros(n);motion=np.zeros(n);conf=np.zeros(n)
        for k in (-5,-3,-2,-1,1,2,3,5):
            if i+k not in raw or bounds[(i+k)//5]!=bounds[t]:continue
            other=raw[i+k]
            d=cdist(hits[:,:2],other[:,:2])
            idx=d.argmin(axis=1)
            err=d[np.arange(n),idx]
            persist+=err<.3
            motion+=(err>.12)&(err<.5+1.25*abs(k))
            conf+=other[idx,2]*np.exp(-err/(.6+.7*abs(k)))
        spot=cdist(hits[:,:2],SPOTS).min(axis=1)
        features=np.column_stack([np.ones(n),hits[:,2],hits[:,2]**2,persist/8,motion/8,
                                  conf/8,np.maximum(0,1-spot/2),np.minimum(4,np.maximum(0,-hits[:,1]))])
        b=fs[t]['ball']
        label=np.full(n,-1)
        if i%5==2 and b[2]==1 and 'air_projection' not in fs[t]:
            delta=np.linalg.norm(hits[:,:2]-(np.array(b[:2])-ORIGIN)*METRES,axis=1)
            label[delta<=1.35]=1
            label[delta>4]=0
        records.append((i,n));design.append(features);truth.extend(label);ticks.extend([t]*n)
    if not design:return {}
    A=np.vstack(design);y=np.array(truth);times=np.array(ticks)
    predictions=A[:,1].copy()
    for fold in range(5):
        test=(times//180)%5==fold
        train=(~test)&(y>=0)&(times%180>1)&(times%180<178)
        if min(np.sum(y[train]==1),np.sum(y[train]==0))<45:continue
        u,v=A[train],y[train]
        def objective(w):
            z=u@w
            return np.logaddexp(0,z).sum()-v@z+.25*(w@w),u.T@(expit(z)-v)+.5*w
        fit=minimize(objective,np.zeros(A.shape[1]),method='L-BFGS-B',jac=True)
        if fit.success:predictions[test]=expit(A[test]@fit.x)
    start=0
    best=old=total=0
    for i,n in records:
        score=predictions[start:start+n]
        observed=y[start:start+n]
        if 1 in observed:
            total+=1
            best+=int(observed[score.argmax()]==1)
            old+=int(observed[raw[i][:,2].argmax()]==1)
        raw[i]=np.column_stack([raw[i],score])
        start+=n
    stats.update(labelled_peaks=int((y>=0).sum()),rank_correct=best,rank_base=old,rank_possible=total)
    return raw


def flight_samples(fs,cams,raw,rays,stats):
    # Vertical bias is observable where radar and image measurements coexist.
    # Fit a free parabola rather than forcing real-world gravity onto game time.
    samples={}
    for t,cam in cams.items():
        b=fs[t]['ball']
        if b[2]!=1:continue
        xy=(np.array(b[:2])-ORIGIN)*METRES
        opts=[]
        for x,y,q,p in raw.get(5*t+2,()):
            if q<.55:continue
            pixel=cam.project([x,y,0])
            h,e=cam.lift(pixel,xy)
            if -.65<=h<=17 and e<1.6:
                opts.append((e+(1-q)*1.3+.035*abs(h),h,e,pixel))
        if not opts:continue
        _,h,e,pixel=min(opts,key=lambda z:z[0])
        if t in rays:
            other,uv=rays[t]
            tri=triangulate(cam,pixel,other,uv)
            if tri is not None and np.linalg.norm(tri[:2]-xy)<1.65 and abs(tri[2]-h)<1.6:
                h=(tri[2]+h)/2
                stats['stereo']+=1
        samples[t]=(h,e)
    return samples


def flights(fs,cams,raw,rays,stats):
    measured=flight_samples(fs,cams,raw,rays,stats)
    candidates=[]
    for lo,hi in shots(fs,True):
        keys=[i for i in range(lo,hi) if i in measured]
        for j,a in enumerate(keys):
            for b in keys[j+3:j+16]:
                if b-a>20:break
                if b-a<4:continue
                ticks=[t for t in keys[j:j+16] if t<=b]
                if max(measured[t][0] for t in ticks)<1.15:continue
                u=(np.array(ticks)-a)/(b-a)
                A=np.column_stack([1-u,u,4*u*(1-u)])
                h=np.array([measured[t][0] for t in ticks])
                fit=np.linalg.lstsq(A,h,rcond=None)[0]
                error=np.abs(h-A@fit)
                accel=8*fit[2]/((b-a)/6)**2
                if min(fit[:2])<-.65 or not 1.5<accel<38 or error.max()>.95:continue
                path=np.array([fs[t]['ball'][:2] for t in ticks])*METRES
                interp=(1-u[:,None])*path[0]+u[:,None]*path[-1]
                if np.linalg.norm(path[-1]-path[0])<4 or np.linalg.norm(path-interp,axis=1).max()>2.2:continue
                candidates.append((len(ticks)-error.mean(),a,b,fit,ticks,accel))
    used=set()
    for _,a,b,fit,ticks,g in sorted(candidates,key=lambda v:-v[0]):
        if any(t in used for t in range(a+1,b)):continue
        z=[]
        for t in range(a,b+1):
            u=(t-a)/(b-a)
            h=float(fit@[1-u,u,4*u*(1-u)])
            z.append(max(0.,h))
        if max(z)>17:continue
        for t,h in enumerate(z,a):
            if t not in cams:continue
            fs[t]['flight3d']=dict(z=round(h,2),gravity=round(float(g),2),anchors=ticks)
            used.add(t)
        stats['arcs']+=1
    stats['height_pairs']=len(measured)
    stats['altitude']=len(used)


def inside(p):
    return -1.1<=p[0]<=106.1 and -1.6<=p[1]<=69.6


def boundary_setup(fs,rows,cams,stats):
    # A stationary body beyond the touchline over many distinct frames followed
    # by a release down the same line. A goalpost can otherwise win the path.
    for lo,hi in shots(fs,True):
        if hi-lo<15:continue
        for left in (True,False):
            edge=0 if left else 68
            track=[]
            for t in range(lo,min(lo+54,hi)):
                if t not in cams:continue
                i=5*t+2-t%2
                people=rows[i][3]
                if not people:continue
                xy=cams[t].ground(np.array(people)[:,:2])
                for p,body in zip(xy,people):
                    if body[3]<.38 or not 3<p[0]<102:continue
                    if -.35<=(edge-p[1])*(1 if left else -1)<=2.65:
                        track.append((t,p[0]))
            if len(track)<12:continue
            clusters=[]
            for _,x in track:
                close={t:u for t,u in track if abs(u-x)<1.65}
                clusters.append(close)
            best=max(clusters,key=len)
            if len(best)<12 or min(best)>lo+4 or max(best)-min(best)>1.65*len(best):continue
            if any(len(g)>.75*len(best) and abs(np.median(list(g.values()))-np.median(list(best.values())))>4 for g in clusters):continue
            hold=np.array([np.median(list(best.values())),edge])
            end=min(hi,lo+60)
            if not any(fs[t]['ball'][2]==7 for t in best):continue
            # Only replace an isolated, repeated false camera lock at a goal frame.
            direct=[t for t in range(lo,end) if fs[t]['ball'][2] in (1,3,4)]
            posts=[t for t in direct if fs[t]['ball'][2]==4 and min(distance(fs[t]['ball'],p)
                   for p in ((14,58),(14,70),(208,58),(208,70)))<1.55]
            if not 2<=len(posts)<=5 or max(posts)-min(posts)>6:continue
            next_obs=[t for t in direct if t>max(posts)]
            if not next_obs or any(t not in posts for t in direct if t<next_obs[0]):continue
            r=next_obs[0]
            target=(np.array(fs[r]['ball'][:2])-ORIGIN)*METRES
            if abs(target[1]-edge)>7 or not 3<=np.linalg.norm(target-hold)<=30:continue
            release=min(max(best),r-max(3,math.ceil(np.linalg.norm(target-hold)/3.7)))
            if release<max(posts) or r-release>12 or max(best)<release-3:continue
            ticks=sorted(t for t in best if t<=release)
            if len(ticks)<10:continue
            for t in range(lo,r):
                f=fs[t]
                u=max(0,(t-release)/(r-release))
                xy=(hold*(1-u)+target*u)/METRES+ORIGIN
                f.setdefault('reconstruction',{})['22']=dict(method='throw',anchors=[[r,22]],ticks=ticks,
                    hold=hold.round(3).tolist(),release=release,posts=posts,previous=f['ball'][:])
                f['ball']=[*xy.round(3).tolist(),6]
                f['supports']['ball']=[r]
                stats['throw']+=1
            break


def corner_setup(fs,rows,model,stats):
    """Distinguish a screen-edge directional arrow from the corner taker.
    Require repeated corner dots, a confirmed restart/release and the same slot
    being covered exclusively by an edge artifact throughout the wide shot.
    """
    from .state_geometry import pose
    for lo,hi in shots(fs,True):
        for r in range(lo+12,hi):
            setup=fs[r-1].get('corner_setup')
            if not setup or fs[r]['ball'][2]!=1 or not fs[r-1].get('restart'):continue
            if len(setup)!=1 or r-lo>110:continue
            key,(j,start,end)=next(iter(setup.items()))
            if r!=end or not lo<=start<end or fs[start]['restart'][0]!='corner':continue
            target=fs[r]['ball'][:2]
            if min(distance(target,[x,y]) for x in (14,208) for y in (11,117))>2.6:continue
            player=fs[r][key][j]
            if player[3]!=6 or distance(player[1:3],target)>2.4:continue
            release=fs[r]['supports'][key][str(player[0])]
            if not release or not all(r<u<hi and fs[u][key][j][3] in (1,3,4)
                                      and distance(fs[u][key][j][1:3],target)<3 for u in release):continue
            dots=[t for t in range(lo,r) if any(max(p[2:4])>=180 and distance(p,target)<2.7
                  for row in rows[5*t:5*t+5] for p in row[2])]
            if len(dots)<12 or dots[0]>lo+6 or dots[-1]<r-8:continue
            screens=[]
            for t in range(lo,start):
                f=fs[t]
                p=f[key][j]
                if p[3] in (1,3):break
                if p[3]!=4:continue
                if not f.get('transform') or not (cam:=pose(model,f['transform'])):break
                px=cam.project([*((np.array(p[1:3])-ORIGIN)*METRES),0])[0]
                screens.append(float(px))
            else:
                if len(screens)<5 or np.ptp(screens)>11 or min(abs(np.median(screens)-e) for e in (16,944))>4:continue
                if any(fs[t]['ball'][2]==3 for t in range(lo,r)):continue
                # A remote isolated blip is possible, a sustained radar path vetoes.
                away=[t for t in range(lo,r) if fs[t]['ball'][2]==1 and distance(fs[t]['ball'],target)>3]
                if len(away)>1:continue
                if any(distance(fs[t][key][k][1:3],target)<2.5 for t in range(lo,r)
                       for k in range(11) if k!=j and fs[t][key][k][3] in (1,3,4)):continue
                if any(-100-j in [q[0] for k,q in enumerate(fs[t][key]) if k!=j] for t in range(lo,r)):continue
                for t in range(lo,r):
                    f=fs[t];p=f[key][j]
                    meta=f.setdefault('reconstruction',{})
                    meta['22']=dict(method='corner',anchors=[[r,22]],ticks=dots,previous=f['ball'])
                    f['supports']['ball']=[r]
                    f['ball']=[*target,6]
                    if t>=start and f.get('corner_setup'):continue
                    slot=j+11*(key=='other')
                    meta[str(slot)]=dict(method='arrow',anchors=[[u,slot] for u in release],
                                         ticks=dots,screen=screens,previous=p[:])
                    f['supports'][key].pop(str(p[0]),None)
                    f['supports'][key][str(-100-j)]=release
                    f[key][j]=[-100-j,*player[1:3],6,lo]
                    stats['arrow']+=1
                stats['corner']+=r-lo
                break


def hypotheses(t,fs,cams,raw,balls,x):
    # Score several possible locations, keeping weak but temporally coherent peaks.
    opts=[]
    for p in balls.get(t,()):
        if inside(p):opts.append((p,.92,'hud',3))
    if t not in cams:return opts
    centre=cams[t]
    z=fs[t].get('flight3d',{}).get('z',0)
    for i in range(5*t,5*t+5):
        for u,v,q,s in raw.get(i,()):
            if q<.38 or s<.035:continue
            pos=np.array([u,v])
            if not inside(pos) or np.linalg.norm(SPOTS-pos,axis=1).min()<1.85:continue
            if z:
                c=centre.centre
                pos+=(c[:2]-pos)*z/c[2]
            nearby=[]
            for k in range(5*t,5*t+5):
                if k==i or k not in raw:continue
                gap=np.linalg.norm(raw[k][:,:2]-[u,v],axis=1)
                if gap.min()<=.48+abs(k-i)*1.15:nearby.append(k)
            if len(nearby)<2:continue
            players=x[t,:22]
            close=bool(np.any(np.linalg.norm(players-pos,axis=1)<1.9))
            score=.47*q+.4*s+.03*len(nearby)-.045*abs(i-5*t-2)
            if close:score+=.045
            if score<.44:continue
            opts.append((pos,score,'flight' if z else ('control' if close else 'free'),len(nearby)+1))
    keep=[]
    for row in sorted(opts,key=lambda z:-z[1]):
        if any(np.linalg.norm(row[0]-p[0])<1.1 for p in keep):continue
        keep.append(row)
    return keep[:6]


def search(sequence,origin,velocity):
    """Bounded beam with missed observations, free motion and impulse alternatives."""
    beam=[(0.,origin,velocity,[],0)]
    for choices in sequence:
        new=[]
        for cost,p,v,history,missing in beam:
            if missing<2:
                pred=p+v
                new.append((cost+1.55,pred,v*.86,history+[(pred,0,'blind',0)],missing+1))
            for row in choices:
                q,confidence,mode,count=row
                dv=q-p
                speed=np.linalg.norm(dv)
                if speed>7.38:continue
                diff=np.linalg.norm(dv-v)
                impulse=min(1.7,.32*diff) if mode=='control' else min(2.5,.4*diff)
                addition=impulse+.045*speed-1.6*confidence
                new.append((cost+addition,q,dv,history+[row],0))
        if not new:break
        beam=sorted(new,key=lambda a:a[0])[:20]
    return beam


def recover_ball(fs,cams,raw,balls,imp,stats):
    x=imp.x
    for lo,hi in shots(fs,True):
        t=lo
        while t<hi:
            if fs[t]['ball'][2]!=7:t+=1;continue
            start=t
            while t<hi and fs[t]['ball'][2]==7:t+=1
            if t-start>54:continue
            pool={i:hypotheses(i,fs,cams,raw,balls,x) for i in range(start,t)}
            options={}
            # A stop flag may be caused by a radar dropout during a challenge.
            # Require local evidence on both sides, never propagate a position
            # through the flag on motion alone.
            if t-start>=3:
                for step in (1,-1):
                    order=list(range(start,t))[::step]
                    seed=next((k for k in order if pool[k] and pool[k][0][1]>.73),None)
                    if seed is None:continue
                    p=pool[seed][0][0]
                    path=[seed]
                    for k in range(seed+step,t if step==1 else start-1,step):
                        if not pool[k] or pool[k][0][1]<.59 or np.linalg.norm(pool[k][0][0]-p)>2.7:break
                        p=pool[k][0][0]
                        path.append(k)
                    if len(path)<4:continue
                    for k in path:
                        q,score,mode,count=pool[k][0]
                        if mode=='flight' or count<3:continue
                        if not np.any(np.linalg.norm(x[k,:22]-q,axis=1)<2.6):continue
                        options[k]=(score,q,mode,count,k,path)
            for step in (1,-1):
                order=list(range(start,t))[::step]
                a=order[0]-step
                if not lo<=a<hi:continue
                evidence=next((k for k in range(a,a-9*step,-step) if lo<=k<hi and np.isfinite(x[k,22,0])),None)
                if evidence is None:continue
                p=(np.array(fs[a]['ball'][:2])-ORIGIN)*METRES
                v=np.zeros(2)
                if lo<=a-step<hi and fs[a-step]['ball'][2]!=7:
                    v=p-(np.array(fs[a-step]['ball'][:2])-ORIGIN)*METRES
                beam=search([pool[i] for i in order],p,v)
                if not beam:continue
                best=beam[0]
                for h,(q,confidence,mode,count) in enumerate(best[3]):
                    if confidence<.56:continue
                    if any(alt[0]-best[0]<.35 and np.linalg.norm(alt[3][h][0]-q)>2 for alt in beam[1:]):continue
                    i=order[h]
                    nearby=[order[z] for z in range(max(0,h-2),min(h+3,len(best[3]))) if best[3][z][1]>.52]
                    if len(nearby)<2 and (confidence<.82 or abs(i-evidence)>2):continue
                    if np.linalg.norm(q-x[evidence,22])>7.4*abs(i-evidence):continue
                    if mode!='hud' and (fs[i].get('air_projection') or fs[i].get('landing_cue')) and not fs[i].get('flight3d'):continue
                    if mode!='hud' and confidence<.71 and abs(i-evidence)>4:continue
                    if i not in options or options[i][0]<confidence:
                        options[i]=(confidence,q,mode,count,evidence,nearby)
            while options:
                bad=set()
                for i,(_,q,*_) in options.items():
                    for u in (i-1,i+1):
                        if not lo<=u<hi:continue
                        other=options[u][1] if u in options else (np.array(fs[u]['ball'][:2])-ORIGIN)*METRES
                        if np.linalg.norm(q-other)>7.39:bad.add(i)
                if not bad:break
                for i in bad:del options[i]
            for i,(confidence,q,mode,count,anchor,nearby) in options.items():
                f=fs[i]
                f.setdefault('reconstruction',{})['22']=dict(method='dense' if anchor==i else 'beam',mode=mode,score=round(float(confidence),4),
                        count=count,ticks=nearby,anchors=[[anchor,22]],previous=f['ball'])
                f['ball']=[*(q/METRES+ORIGIN).round(3).tolist(),6]
                f['supports']['ball']=[anchor]
                stats['beam']+=1

