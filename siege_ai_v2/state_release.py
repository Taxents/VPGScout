"""Cross-cut keeper carry and out-of-frame airborne release reconstruction."""
import numpy as np
from scipy.optimize import least_squares
from .state_geometry import METRES,ORIGIN,subpose
from .state_graph import DIRECT,SIDES
from .continuous_replay import shots
from .replay_motion import between,distance


def keeper(fs,rows,cams,stats):
    # A rare saturated turquoise jersey is used only when a near-goal radar
    # ball, the body, optical continuity and the outgoing trajectory all agree.
    for a,f in enumerate(fs):
        if not f['live'] or f['ball'][2]!=1 or a+12>=len(fs):continue
        pos=f['ball'][:2]
        goal=min((14,208),key=lambda x:abs(pos[0]-x))
        if distance(pos,(goal,64))>10:continue
        b=next((t for t in range(a+1,min(a+54,len(fs))) if fs[t]['live'] and fs[t]['ball'][2] in DIRECT),None)
        if b is None or b-a<12 or not all(g['live'] for g in fs[a:b+1]):continue
        if not any(g['ball'][2]==7 for g in fs[a+1:b]):continue
        if any(g.get('stop') or g.get('reconstruction',{}).get('22') for g in fs[a:b]):continue
        if max(z[0][3] for z in rows[5*a:5*b+3])>11:continue
        if not 8<distance(pos,fs[b]['ball'])<36:continue
        reads=[];prev=None
        for t in range(a,b):
            people=rows[t*5+2-t%2][3]
            teal=[q for q in people if q[3]>.4 and q[5]>q[6]+55 and q[4]>q[6]+30
                  and q[5]>q[4]+18 and 60<q[0]<900 and 120<q[1]<405]
            if len(teal)!=1:continue
            u,v=teal[0][:2]
            if prev is not None and np.linalg.norm(np.array([u,v])-prev)>50:break
            prev=np.array([u,v])
            start=pos if not reads else reads[-1][1]
            candidates=[(p[1:3],k,j) for k in SIDES for j,p in enumerate(fs[t][k])
                        if p[3] in DIRECT and distance(start,p[1:3])<2.25 and distance(p[1:3],(goal,64))<12]
            if len(candidates)!=1:continue
            pt,key,j=candidates[0]
            if t in cams and np.linalg.norm(cams[t].ground([u,v])-(np.array(pt)-ORIGIN)*METRES)>1.85:continue
            reads.append((t,pt,key,j,u,v))
        if len(reads)<.78*(b-a) or reads[0][0]!=a or reads[-1][0]<b-4:continue
        if max(np.diff([r[0] for r in reads]))>3:continue
        if max(distance(pos,r[1]) for r in reads[:8])>2.65:continue
        release=next((r for r in reversed(reads) if 1.65<=distance(r[1],fs[b]['ball'])/(b-r[0])<=3.35),None)
        if not release or b-release[0]>8 or release[0]<a+8:continue
        route={t:p for t,p,*_ in reads if t<=release[0]}
        route[b]=fs[b]['ball'][:2]
        evidence=[[t,key,j,u,v] for t,p,key,j,u,v in reads if t<=release[0]]
        for t in range(a+1,b):
            l=max(i for i in route if i<=t);r=min(i for i in route if i>t)
            g=fs[t]
            g.setdefault('reconstruction',{})['22']=dict(method='keeper',anchors=[[a,22],[b,22]],
                        release=release[0],evidence=evidence,previous=g['ball'])
            g['ball']=[*between(route[l],route[r],(t-l)/(r-l)),6]
            g['supports']['ball']=[a,b]
            stats['keeper']+=1


def fit_launch(samples,target,landing,origin):
    # Unknown launch position, initial height, and effective acceleration.
    # The horizontal path ends at the independently observed landing cross.
    # In early frames a single ray is ambiguous. Fit the full rise together.
    t=np.array([q[0] for q in samples])
    u=t/landing
    ground=np.array([cam.ground(uv) for _,cam,uv in samples])
    centres=np.array([cam.centre for _,cam,uv in samples])
    vec=(centres[:,:2]-ground)/centres[:,2:]
    def residual(x):
        h=x[2]*(1-u)+.5*x[3]*t*(landing-t)
        xy=x[:2]+(target-x[:2])*u[:,None]
        return np.r_[(ground+h[:,None]*vec-xy).ravel(),(x[:2]-origin)/2,(x[3]-10)/6]
    sol=least_squares(residual,[*origin,5,12],bounds=([-1,-1,.3,3],[106,69,13,35]),loss='soft_l1')
    if not sol.success or np.linalg.norm(sol.x[:2]-origin)>4:return
    if np.median(np.linalg.norm(sol.fun[:-3].reshape(-1,2),axis=1))>1.3:return
    return sol.x


def clearance(fs,rows,cams,cues,stats):
    for lo,hi in shots(fs,True):
        if lo not in cams or fs[lo]['ball'][2]!=7 or hi-lo<10:continue
        end=next((i for i in range(lo,min(lo+28,hi)) if fs[i]['ball'][2] in DIRECT),None)
        if not end or end-lo<9 or any('22' in f.get('reconstruction',{}) for f in fs[lo:end]):continue
        markers=[]
        for t in range(lo+3,end):
            if t not in cams:continue
            for p in cues.get(t,()):
                if p[0]=='cross':markers.append((t,cams[t].ground(p[1:3])))
        if not markers:continue
        groups=[{t:xy for t,xy in markers if np.linalg.norm(xy-p)<1.25} for _,p in markers]
        group=max(groups,key=len)
        if len(group)<4 or max(group)-min(group)<4:continue
        target=np.median(list(group.values()),axis=0)
        if np.linalg.norm(target-(np.array(fs[end]['ball'][:2])-ORIGIN)*METRES)>8:continue
        landing=min(end-1,max(group)+1)
        if end-landing>5:continue
        track=[]
        for i in range(5*lo,5*lo+16):
            peaks=[(u,v,q) for u,v,q in rows[i][1] if q>.73 and 35<u<920 and 28<v<275]
            if track:peaks=[p for p in peaks if 0<track[-1][2][1]-p[1]<24 and abs(p[0]-track[-1][2][0])<20]
            if not peaks or i//5 not in cams:break
            uv=max(peaks,key=lambda p:p[2])[:2]
            track.append(((i-5*lo)/30,subpose(cams,fs,i//5,i%5-2),uv))
        if len(track)<8 or track[0][2][1]-track[-1][2][1]<42:continue
        starts=[(np.array(p[1:3])-ORIGIN)*METRES for k in SIDES for p in fs[lo][k] if p[3] in DIRECT]
        # A nearby contrasting goalkeeper is a stronger launch constraint
        # than arbitrary bodies elsewhere in the area. Require several frames
        # of the same distinct shirt, aligned with a tracked footpoint.
        keep=[]
        for t in range(lo,lo+3):
            if t not in cams:continue
            for u,v,h,q,b,g,r in rows[t*5+2-t%2][3]:
                if g-r>55 and b-r>30 and g-b>18 and abs(u-track[0][2][0])<65:
                    keep.append(cams[t].ground([u,v]))
        if len(keep)==3 and np.linalg.norm(np.ptp(keep,axis=0))<2.8:
            centre=np.median(keep,axis=0)
            if any(np.linalg.norm(p-centre)<1.9 for p in starts):starts=[centre]
        matches=[]
        for start in starts:
            if min(start[0],105-start[0])>16 or abs(start[1]-34)>14:continue
            fit=fit_launch(track,target,(landing-lo+.4)/6,start)
            if fit is not None:matches.append(fit)
        if not matches or np.linalg.norm(np.ptp(np.array(matches)[:,:2],axis=0))>3:continue
        launch=np.median(matches,axis=0)
        duration=(landing-lo+.4)/6
        if not 7<=np.linalg.norm(launch[:2]-target)/duration<=32:continue
        if distance(target/METRES+ORIGIN,fs[end]['ball'])>5*(end-landing):continue
        for t in range(lo,end):
            f=fs[t]
            if t<=landing:
                dt=(t-lo+.4)/6
                h=launch[2]*(1-dt/duration)+.5*launch[3]*dt*(duration-dt)
                xy=launch[:2]+(target-launch[:2])*dt/duration
                f['flight3d']=dict(z=round(max(0.,float(h)),2),gravity=round(float(launch[3]),2),anchors=sorted(group))
                pos=(xy/METRES+ORIGIN).round(3).tolist()
            else:pos=between(target/METRES+ORIGIN,fs[end]['ball'][:2],(t-landing)/(end-landing))
            f.setdefault('reconstruction',{})['22']=dict(method='launch',anchors=[[end,22]],ticks=sorted(group),
                 landing=landing,target=target.tolist(),launch=launch.tolist(),start=lo,
                 rise=[uv for _,_,uv in track],previous=f['ball'])
            f['ball']=[*pos,6]
            f['supports']['ball']=[end]
            stats['launch']+=1
