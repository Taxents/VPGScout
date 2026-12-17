"""Recognise throws travelling along the line under the mini-map.

The HUD obscures the taker and may hide the ball until it has left the
hands. Search backwards from a short *moving* image track. Fit only the
first two thirds of a second. Height is an estimate conditioned on a hand
release, not a stereo measurement. Stop before a possible receiving duel.
"""
import numpy as np
from .recovery_launch import collect,smooth_residual
from .recovery_routes import camera,encode
from .recovery_air import rays,evaluate,baseline
from .scouting_actions import xy


def tempo(clock,t):
    # A slow reading can straddle the return to normal play.
    return [[round(6*s),v] for s,v in clock if t-39<=s*6<=t+10]


def delayed(clock,t):
    return any(12<=j-i<=30 and 1<=v-u<=.55*(j-i) and t-22<=j<=t+10
               for (i,u),(j,v) in zip(clock,clock[1:]))


def eligible(f):
    return (f["live"] and not f.get("review_phase") and not f.get("stop")
            and not f.get("flight3d") and f["ball"][2] not in (1,3))


def releases(fs,rows,model,clock):
    if not clock:return
    for t in range(5,len(fs)-4):
        if not eligible(fs[t]):continue
        row=rows[5*(t+1)+2][1]
        if not any(.75<=q<=1 and 200<x<780 and 437<=y<=479 for x,y,q in row):continue
        if not all(eligible(f) and not f["cut"] for f in fs[t:t+5]):continue
        readings=tempo(clock,t)
        if not delayed(readings,t):continue
        view=collect(fs,rows,model,None,t,t+4)
        if not view or len(view["pixels"])<15:continue
        for line in launches(view):
            x0=line[0]
            boots=[]
            for j in range(t,max(-1,t-73),-1):
                if not eligible(fs[j]) or (j<t and fs[j+1]["cut"]):break
                if (boots and boots[-1][0]-j>11) or (not boots and t-j>1):break
                cam=camera(fs[j],model)
                if not cam:continue
                batch=[]
                for x,y,h,q,*_ in rows[5*j+2-j%2][3]:
                    if not (482<=y<=523 and 20<h<64 and q>=.35):continue
                    X,Y=cam.ground([x,y])
                    if abs(X-x0)<1.9 and 65.7<Y<71.5:batch.append((abs(X-x0),[j,x,y,h,q]))
                if batch:
                    foot=min(batch)[1]
                    if boots:
                        last=boots[0]
                        release=camera(fs[last[0]],model).ground(last[1:3])
                        if abs(cam.ground(foot[1:3])[0]-release[0])>1.8:continue
                    boots.append(foot)
            # A different player may have just run the ball out of play.
            # Begin at a settled group of observations of the waiting body.
            if len(boots)<6:continue
            xs=[camera(fs[j],model).ground([x,y])[0] for j,x,y,*_ in boots]
            loc=np.median(xs[:6])
            while len(boots)>=6 and (abs(xs[-1]-loc)>1.45 or np.std(xs[-4:])>.6 or
                                     abs(np.median(xs[-4:])-loc)>1.15):
                boots.pop()
                xs.pop()
            if len(boots)<6:continue
            yield dict(kind="short_throw",first=boots[-1][0],last=t,clock=readings,
                       view=view,boots=boots[::-1])
            break


def launches(view):
    """Four time-ordered samples. Require continuous motion away from a hand."""
    data=rays(view)
    batch=[data[(data[:,0]==i)&(data[:,3]>=.72)&(data[:,2]>390)] for i in (5,10,15,20)]
    from itertools import product
    for points in product(*batch):
        p,q,r,s=points
        if not (437<=p[2]<=479 and 200<p[1]<780 and 9<p[2]-q[2]<30 and
                2<q[2]-r[2]<19 and -5<r[2]-s[2]<12):continue
        obs=np.asarray(points)
        delta=np.diff(obs[:,1:3],axis=0)
        if not (20<abs(delta[0,0])<69 and min(np.sign(delta[0,0])*delta[:,0])>8
                and np.max(np.linalg.norm(np.diff(delta,axis=0),axis=1))<23):continue
        centres=obs[:,5:7]+obs[:,7:9]*2.05
        diff=np.diff(centres[:,0])
        if not (1.<min(abs(diff)) and max(abs(diff))<3.6 and abs(diff[0]-diff[-1])<1.3 and
                66<centres[0,1]<70.2 and 63.<centres[-1,1]<68.8):continue
        yield float(centres[0,0]-diff[0]),obs,data


def liftoff(view,obs,data,origin):
    # The camera rays constrain all three axes except depth. A throw must
    # leave the player's hands above the line. Use a short ballistic prior
    # and keep the horizontal speed smooth. Do not extrapolate to a landing.
    direction=np.sign(obs[1,1]-obs[0,1])
    train=data[np.isin(data[:,0]%5,(0,2,4))&(data[:,0]>=2)]
    test=data[np.isin(data[:,0]%5,(1,3))&(data[:,0]>=3)&(data[:,3]>=.68)]
    if len(train)<10 or len(np.unique(test[:,0]))<6:return
    guess=obs[:,1:3]
    pred=np.vstack((guess[0]-(guess[1]-guess[0]),guess))
    keep=[]
    for j in np.unique(train[:,0]):
        frame=train[train[:,0]==j]
        desired=np.array([np.interp(j,[0,5,10,15,20],v) for v in pred.T])
        error=np.linalg.norm(frame[:,1:3]-desired,axis=1)
        if error.min()<9:keep.append(frame[np.argmin(error)])
    if len(keep)<10:return
    samples=np.array(keep)
    # Estimate horizontal and vertical speeds with the release on the line.
    # An additional weak prior on the final height regularises the almost
    # parallel rays of a single wide camera.
    best=None
    for z0,shift in ((z,k) for z in (1.60,1.85,2.1,2.35) for k in (0.,1.,2.,3.)):
        tau=np.maximum(0,(samples[:,0]-shift)/30)
        displacement=samples[:,5:7]-origin+samples[:,7:9]*(z0-4.905*tau[:,None]**2)
        A=np.broadcast_to(np.eye(2,3),(len(samples),2,3)).copy()
        A[:,:,2]=-samples[:,7:9]
        A*=tau[:,None,None]
        speed=np.linalg.lstsq(np.vstack([A.reshape(-1,3),[0,0,1.],[0,.4,0]]),
                             np.r_[displacement.ravel(),2.45,-.8],rcond=None)[0]
        if not (6.2<speed[0]*direction<20 and -8.<speed[1]<=.05 and .5<speed[2]<5.):continue
        u=np.maximum(0,(np.arange(21)-shift)/30.)
        path=np.array([*origin,z0])+u[:,None]*speed
        path[:,2]-=4.905*u**2
        if path[-1,2]<.55 or path[-1,2]>2.7 or np.min(path[:,:2])<0 or max(path[:,0])>105:continue
        cost=evaluate(view,samples,path)[2]+abs(z0-2.)*1.5
        if best is None or cost<best[0]:best=(cost,path)
    if not best or best[0]>11.:return
    path=smooth_residual(best[1],samples,[])
    check=evaluate(view,test,path)
    flat=path.copy()
    flat[:,2]=0.
    ref=evaluate(view,test,flat)
    if check[0]<max(6,.82*check[1]) or check[2]>10.5 or check[2]+10>ref[2]:return
    return path,check,ref,test,len(keep)


def solve(fs,proof):
    from .recovery_restart import clear,place
    a,t=proof["first"],proof["last"]
    view=proof["view"]
    if not (t+4<len(fs) and 5<=t-a<=72 and clear(fs,a,t+4) and all(eligible(f) for f in fs[a:t+5])
            and view["first"]==t and view["last"]==t+4 and .0002<view["lens"]<.004
            and .2<view["ratio"]<.85 and delayed(proof["clock"],t)):return
    if sum(f["ball"][2]!=7 for f in fs[a:t+1])>7:return
    boots=proof["boots"]
    if not (max(6,.48*(t-a+1))<=len(boots)<=t-a+1 and boots[0][0]==a and boots[-1][0]>=t-1
            and boots[-1][0]<=t and all(0<j[0]-i[0]<=11 for i,j in zip(boots,boots[1:]))):return
    feet=[]
    for i,x,y,h,q in boots:
        cam=camera(fs[i],view)
        if not cam or not (482<=y<=523 and 20<h<64 and .35<=q<=1):return
        feet.append(cam.ground([x,y]))
    loc=np.median(feet[-6:],axis=0)
    if not (66.<loc[1]<70.1 and abs(feet[0][0]-loc[0])<=1.45 and
            np.std(np.array(feet[:4])[:,0])<=.6 and abs(np.median(feet[:4],axis=0)[0]-loc[0])<=1.15
            and np.std(np.array(feet)[:,0])<.9 and
            max(abs(v[0]-loc[0]) for v in feet)<2.1):return
    origin=[float(loc[0]),68.]
    for X,obs,data in launches(view):
        if abs(X-origin[0])>1.3:continue
        palm=obs[0,1:3]-.85*(obs[1,1:3]-obs[0,1:3])
        if abs(palm[0]-boots[-1][1])>32 or not 11<boots[-1][2]-palm[1]<62:continue
        result=liftoff(view,obs,data,origin)
        if not result:continue
        world,after,flat,test,size=result
        before=evaluate(view,test,baseline(fs,t,t+4))
        if after[0]<before[0] or after[2]>before[2]+2.:continue
        tail={t+i:world[5*i,:2] for i in range(1,5)}
        r=place(fs,a,t,origin,"throw_in",len(feet),tail)
        if not r or min(r["path"])!=a:continue
        # The guide points needed to bridge the fade are never touches.
        for j in range(a,t+1):r["phases"][j]="throw_in"
        xyz=[[*encode(v[:2]),round(float(v[2]),4)] for v in world]
        r["lift"]=dict(xyz=xyz,first=t,last=t+4,gravity=9.81,anchors=[],training=size,
                       before=before,flat=flat,after=after,method="hand release estimate")
        r["summary"]["resolution"]="aerial"
        return r
