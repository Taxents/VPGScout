"""Anonymous multi-target gap reconciliation. Direct readings are fixed vertices."""
from collections import defaultdict,Counter
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import lsqr
from .state_geometry import ORIGIN,METRES
from .state_graph import SIDES,Imputer,slow_deep
from .state_observations import calibrate_sensors,sensors,pairs
from .continuous_replay import shots
from .replay_motion import distance


def slot(f,j):
    return f[SIDES[j//11]][j%11]


def cuts_flow(fs,x):
    """Minimum-cost path cover of tracklets across consecutive camera shots.

    Edges connect only adjacent live shots with an independently established
    player constellation. Unit capacity and separate birth/death edges allow
    a path to stop. Fixed tracklet costs decompose by boundary.
    """
    previous=None
    links={}
    for lo,hi in shots(fs):
        before=previous
        previous=(lo,hi)
        if not before or before[1]!=lo or any(fs[i].get('stop') or fs[i].get('kick_view')
                                               for i in (lo-1,lo)):continue
        def ends(start,step,length):
            points={}
            for t in range(start,start+step*length,step):
                for i in np.flatnonzero(np.isfinite(x[t,:22,0])):
                    points.setdefault(int(i),(t,x[t,i]))
            return points
        a=ends(lo-1,-1,min(lo-before[0],12))
        b=ends(lo,1,min(hi-lo,12))
        assignments=[]
        for s in (0,1):
            left=[j for j in a if j//11==s]
            right=[j for j in b if j//11==s]
            if not left or not right:continue
            c=np.full((len(left),len(right)),1e4)
            for u,j in enumerate(left):
                for v,k in enumerate(right):
                    t,p=a[j];r,q=b[k]
                    if r-t>15:continue
                    delta=np.linalg.norm(q-p)
                    if delta>min(9,1.9*(r-t)+.65):continue
                    pred=[]
                    if t>before[0] and np.isfinite(x[t-1,j,0]):
                        pred.append(np.linalg.norm(p+(p-x[t-1,j])*min(4,r-t)-q))
                    if r+1<hi and np.isfinite(x[r+1,k,0]):
                        pred.append(np.linalg.norm(q+(q-x[r+1,k])*min(4,r-t)-p))
                    score=.45*delta+.55*(np.mean(pred) if pred else delta)
                    c[u,v]=score/(.85+.48*(r-t))
            u,v=linear_sum_assignment(np.c_[c,np.full((len(left),len(left)),1.9)])
            for row,col in zip(u,v):
                if col>=len(right):continue
                alt=min(np.min(np.delete(c[row],col),initial=100),
                        np.min(np.delete(c[:,col],row),initial=100))
                if alt-c[row,col]<.55 or c[row,col]>1.65:continue
                j,k=left[row],right[col]
                assignments.append((s,j,k,a[j][0],b[k][0]))
        counts=Counter(s for s,j,k,t,r in assignments if r-t<=4)
        if min(counts[0],counts[1])<3 or sum(counts.values())<9:continue
        for s,j,k,t,r in assignments:
            if r==t+1:continue
            for i in range(t+1,r):
                links[i,j if i<lo else k]=[(t,j),(r,k)]
    return links


def tracks(fs,x):
    """Create one problem per missing run, retaining the actual shot anchors."""
    links=cuts_flow(fs,x)
    result=[]
    for a,b in shots(fs):
        for j in range(22):
            valid=np.flatnonzero(np.isfinite(x[a:b,j,0]))+a
            t=a
            while t<b:
                if slot(fs[t],j)[3]!=7:t+=1;continue
                start=t
                while t<b and slot(fs[t],j)[3]==7:t+=1
                left=valid[valid<start];right=valid[valid>=t]
                endpoints=[]
                if len(left):endpoints.append((int(left[-1]),j))
                if len(right):endpoints.append((int(right[0]),j))
                linked=links.get((start,j)) or links.get((t-1,j))
                if linked and linked[0][0]<start and linked[-1][0]>=t:endpoints=linked
                result.append((j,start,t,endpoints,a,b))
    return result


def graph_prior(imp,j,t,ends):
    if not ends:return
    if len(ends)==2:
        (a,p),(b,q)=ends
        start,finish=imp.x[a,p],imp.x[b,q]
        if b-a>48 or np.linalg.norm(finish-start)>1.95*(b-a):return
        u=(t-a)/(b-a)
        predicted=start*(1-u)+finish*u
        sigma=.6+.34*min(t-a,b-t)
        both=[imp.predict(t,j,k) for k,s in ends if s==j]
        if len(both)==2 and all(v is not None for v in both):
            alt=both[0][0]*(1-u)+both[1][0]*u
            if np.linalg.norm(alt-predicted)<2:predicted=.6*predicted+.4*alt
        return predicted,sigma,'bridge'
    a,k=ends[0]
    h=abs(t-a)
    if h>48:return
    model=imp.predict(t,j,a)
    if model is not None:
        return model[0],model[1],'interaction'
    return imp.x[a,k],.8+h*1.35,'anchor'


def local_anchors(ends,slot,start,stop):
    """Only a within-shot track can be promoted from a bridge to linked feet."""
    return bool(ends) and all(start<=t<stop and j==slot for t,j in ends)


def observations(fs,rows,cams,x,peer,needed):
    proto,radar,scores=calibrate_sensors(rows,cams,x)
    found={};balls={}
    for t in sorted(needed):
        if 5*t+4>=len(rows):continue
        obs,ball=sensors(t,fs,rows,cams,proto,radar,x)
        if t in peer:
            u,groups,rb=peer[t]
            extra=[]
            known=x[t,:22]
            ids=np.flatnonzero(np.isfinite(known[:,0]))
            hits=sum(len(pairs(cdist(known[ids[ids//11==s]],(groups[s]-ORIGIN)*METRES),1.75)) for s in (0,1))
            if hits>=7:
                taken=list(known[ids])+list(obs[:,:2])
                for s in (0,1):
                    for xy in (groups[s]-ORIGIN)*METRES:
                        if min(np.linalg.norm(xy-p) for p in taken)<1.65:continue
                        extra.append([*xy,s,1.,3,1])
                        taken.append(xy)
                if extra:obs=np.vstack([obs,extra])
                if rb is not None:ball.append((np.asarray(rb[:2])-ORIGIN)*METRES)
        found[t]=obs
        balls[t]=ball
    return found,balls,dict(kit=proto.tolist() if proto is not None else None,
                            radar=radar.tolist() if radar is not None else None,links=scores.tolist())


def allocate(points,priors,found):
    # Unit-capacity assignment. A missing player may decline all candidates.
    used={}
    bytime=defaultdict(list)
    for t,j in points:
        if len(found.get(t,())):bytime[t].append(j)
    for t,ids in bytime.items():
        obs=found[t]
        c=cdist([points[t,j] for j in ids],obs[:,:2])
        for r,j in enumerate(ids):
            p,sig,_=priors[t,j]
            gap=np.linalg.norm(obs[:,:2]-p,axis=1)
            c[r]+=obs[:,3]*.35+.2*gap
            c[r,(gap>min(7,sig+1.25))|((obs[:,2]>=0)&(obs[:,2]!=j//11))]=1e4
        ii,jj=linear_sum_assignment(np.c_[c,np.full((len(ids),len(ids)),4.25)])
        for r,k in zip(ii,jj):
            if k>=len(obs):continue
            if np.min(np.delete(c[:,k],r),initial=100)-c[r,k]<.8:continue
            if np.min(np.delete(c[r],k),initial=100)-c[r,k]<.45:continue
            used[t,ids[r]]=obs[k]
    return used


def optimize(fs,runs,priors,used,points):
    """Joint sparse trajectory solve with smooth acceleration and a robust
    same-side exclusion term. Only unknown points are variables.
    """
    ids={key:i for i,key in enumerate(points)}
    if not ids:return {}
    rows=[];cols=[];coeff=[];rhs=[]
    def factor(terms,value,weight):
        for key,w in terms:
            rows.append(len(rhs));cols.append(ids[key]);coeff.append(weight*w)
        rhs.append(value*weight)
    for key,p in points.items():
        centre,sigma,_=priors[key]
        factor([(key,1)],centre,1/max(1,sigma))
        if key in used:
            q=used[key]
            factor([(key,1)],q[:2],1/max(.6,q[3]))
        t,j=key
        for k in range(j//11*11,j):
            if (t,k) not in points:continue
            diff=p-points[t,k]
            size=np.linalg.norm(diff)
            if .01<size<.95:
                factor([(key,1),((t,k),-1)],diff/size*.95,.6)
    for j,start,end,ends,a,b in runs:
        for t in range(max(a+1,start-1),min(b-1,end+1)):
            terms=[];value=np.zeros(2)
            for u,w in ((t-1,1),(t,-2),(t+1,1)):
                if (u,j) in ids:terms.append(((u,j),w))
                else:value-=w*(np.array(slot(fs[u],j)[1:3])-ORIGIN)*METRES
            if terms:factor(terms,value,1.35)
    A=coo_matrix((coeff,(rows,cols)),shape=(len(rhs),len(ids))).tocsr()
    y=np.asarray(rhs)
    z=np.column_stack([lsqr(A,v,atol=1e-7,btol=1e-7,iter_lim=160)[0] for v in y.T])
    return {k:z[i] for k,i in ids.items()}


def recover_players(fs,rows,cams,peer,imp,stats):
    x=imp.x
    runs=tracks(fs,x)
    needed={i for i,f in enumerate(fs) if f['live'] and f['ball'][2]==7}
    for _,start,end,_,_,_ in runs:needed.update(range(start,end))
    found,balls,summary=observations(fs,rows,cams,x,peer,needed)
    priors={}
    for j,start,end,ends,a,b in runs:
        for t in range(start,end):
            p=graph_prior(imp,j,t,ends)
            if p is not None:priors[t,j]=p
    points={k:v[0] for k,v in priors.items()}
    for _ in range(3):
        used=allocate(points,priors,found)
        points=optimize(fs,runs,priors,used,points)
    for j,start,end,ends,a,b in runs:
        proposals={}
        for t in range(start,end):
            if (t,j) not in points:continue
            point=points[t,j];mean,sigma,kind=priors[t,j]
            obs=used.get((t,j))
            if np.any(point<[-1,-1]) or np.any(point>[106,69]):continue
            mates=x[t,11*(j//11):11*(j//11+1)]
            if np.any(np.linalg.norm(mates-point,axis=1)<.68):continue
            near=[i for i in range(max(start,t-3),min(end,t+4)) if (i,j) in used
                  and np.linalg.norm(used[i,j][:2]-points[i,j])<1.6]
            if (local_anchors(ends,j,a,b) and obs is not None and len(near)>=3
                    and np.linalg.norm(point-obs[:2])<=1.4):
                kind='linked';sigma=obs[3]+.55
            elif kind=='bridge' and sigma<=2.4 and np.linalg.norm(point-mean)<1.5:pass
            elif kind=='interaction' and sigma<=1.65 and np.linalg.norm(point-mean)<1:pass
            else:continue
            if any(np.linalg.norm(point-x[u,k])>2.3*abs(t-u)+.6 for u,k in ends):continue
            proposals[t]=((point/METRES+ORIGIN).round(3).tolist(),
                          dict(method=kind,anchors=ends,radius=round(float(sigma),3),
                               hits=[[i,*used[i,j][:2].round(3).tolist(),int(used[i,j][4])] for i in near]))
        # Transactional acceptance including both boundaries and unresolved guides.
        while proposals:
            bad=set()
            for t,(xy,_) in proposals.items():
                for u in (t-1,t+1):
                    if a<=u<b and distance(xy,proposals[u][0] if u in proposals else slot(fs[u],j)[1:3])>2.99:
                        bad.add(t)
            if not bad:break
            for t in bad:del proposals[t]
        for t,(xy,meta) in proposals.items():
            f=fs[t];p=slot(f,j)
            meta['previous']=p[1:4].copy()
            p[1:4]=[*xy,6]
            f.setdefault('reconstruction',{})[str(j)]=meta
            f['supports'][SIDES[j//11]][str(p[0])]=[u for u,k in ends]
            stats[meta['method']]+=1
    # Keep a motion estimate even when evidence is too weak to credit the
    # location. Scale each correction jointly over its run, including both seams.
    for j,start,end,ends,a,b in runs:
        proposed={}
        original={}
        for t in range(start,end):
            p=slot(fs[t],j)
            if p[3]!=7 or (t,j) not in points:continue
            mean,sigma,kind=priors[t,j]
            if kind=='anchor':continue
            raw=(np.array(p[1:3])-ORIGIN)*METRES
            target=points[t,j]
            step=target-raw
            original[t]=step*min(.8,5/max(.01,np.linalg.norm(step)))
            if kind=='interaction' and (t,j) not in used:
                # Team movement overpredicts displacement near a stationary
                # goalmouth. Apply only to weak, one-sided display guides.
                u,_=ends[0]
                history=x[u-np.sign(t-u)*np.arange(4),j]
                if slow_deep(history):
                    target=history[0]+.2*(target-history[0])
            step=target-raw
            proposed[t]=step*min(.8,5/max(.01,np.linalg.norm(step)))
        if not proposed:continue
        def guarded(delta):
            mates=[k for k in range(j//11*11,j//11*11+11) if k!=j]
            for w in (1.,.5,.25,.125):
                result={}
                for t,v in delta.items():
                    xy=slot(fs[t],j)[1:3]
                    target=(np.array(xy)+v*w/METRES).round(3)
                    if distance(xy,target)>=.03:result[t]=target
                path=np.array([result.get(t,slot(fs[t],j)[1:3])
                               for t in range(max(a,start-1),min(b,end+1))])
                if np.any(np.linalg.norm(np.diff(path,axis=0)*METRES,axis=1)>3):continue
                if np.any(path<[11,7]) or np.any(path>[212,120]):continue
                if any(distance(v,slot(fs[t],k)[1:3])<.75 for t,v in result.items() for k in mates):continue
                return result
            return {}
        selected=guarded(original)
        if any(not np.array_equal(proposed[t],original[t]) for t in proposed):
            alt=guarded(proposed)
            # Compare the actual rounded paths after seam and crowd checks.
            times=range(max(a,start-2),min(b,end+2))
            def path(result):
                return np.array([result.get(t,slot(fs[t],j)[1:3]) for t in times])*METRES
            old,new=path(selected),path(alt)
            changed=np.any(old!=new,axis=1)
            affected=changed[:-2]|changed[1:-1]|changed[2:]
            def roughness(xy):
                change=np.linalg.norm(np.diff(xy,n=2,axis=0)[affected],axis=1)
                return np.array([change.max(initial=0),change.sum()])
            if alt and np.all(roughness(new)<=roughness(old)+1e-6):selected=alt
        for t,target in selected.items():
            p=slot(fs[t],j)
            fs[t].setdefault('uncertain_motion',{})[str(j)]=[priors[t,j][2],round(float(priors[t,j][1]),2),p[1:3]]
            p[1:3]=target.tolist()
            stats['uncertain_motion']+=1
    return balls,summary
