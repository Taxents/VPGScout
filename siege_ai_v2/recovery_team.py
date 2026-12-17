"""Recover an unrepresented teammate when a single runner fills two tracks.

A sparse assignment covers overlapping time layers with eleven disjoint
paths. Only real, persistent HUD peaks may extend the candidate set. Raw
path IDs are anonymous. A nonidentity exit permutation cannot carry names.
"""
from collections import Counter
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching
from scipy.spatial.distance import cdist
from .state_geometry import METRES
from .continuous_replay import shots
from .scouting_actions import DIRECT,SIDES


def collect(fs,rows,model,kits,peaks,side,a,b):
    from .recovery_pair import kit_filter,index
    from .anonymous_projection import rectify
    feet=[];checks=[]
    for t in range(a,b):
        frame=fs[t]
        fit=frame.get("transform")
        observed=[]
        if fit and fit[2]>=3 and not frame.get("supplemental_pose") and kits is not None:
            detections=kit_filter(rows[index(t)][3],kits,side,threshold=.72)
            if detections:
                loc=rectify(np.asarray(detections)[:,:2],model["lens"],model["ratio"])*fit[0]+fit[1]
                observed=[p.round(3).tolist() for p in loc if 12<p[0]<211 and 8<p[1]<119]
        feet.append(observed)
        if t==b-1 or not fit or fit[2]<3 or kits is None:continue
        after=fs[t+1].get("transform")
        if not after or after[2]<3 or fs[t+1].get("supplemental_pose") or frame.get("supplemental_pose"):continue
        for i in range(index(t)+2,index(t+1),2):
            det=kit_filter(rows[i][3],kits,side,threshold=.72)
            if not det:continue
            u=(i-index(t))/(index(t+1)-index(t))
            scale=(1-u)*fit[0]+u*after[0]
            origin=(1-u)*np.array(fit[1])+u*np.array(after[1])
            loc=rectify(np.asarray(det)[:,:2],model["lens"],model["ratio"])*scale+origin
            checks.append([t-a,u,loc.round(3).tolist()])
    return dict(start=a,end=b,side=side,feet=feet,checks=checks,
                signals=[r[:,:5].tolist() for r in peaks[a:b]])


def links(points,queries,radius):
    if not len(points) or not len(queries):return []
    dist=cdist(points,queries)
    ii,jj=linear_sum_assignment(np.where(dist<=radius,dist,200.))
    return [(int(i),int(j)) for i,j in zip(ii,jj) if dist[i,j]<=radius]


def hypotheses(raw,side):
    """Require corroboration both before and after each extra observation."""
    column=side+2
    peaks=[]
    for row in raw:
        data=np.asarray(row,dtype=float).reshape(-1,5)
        ids=(data[:,column]>=178)&(data[:,column]>=data[:,2:5].max(1))
        peaks.append(data[ids][:,[0,1,column]])
    result=[np.empty((0,3)) for p in raw]
    neighbours=[links(l[:,:2]*METRES,r[:,:2]*METRES,2.38) for l,r in zip(peaks,peaks[1:])]
    for t in range(1,len(raw)-1):
        left={j:i for i,j in neighbours[t-1]}
        right=dict(neighbours[t])
        keep=[]
        for j in sorted(left.keys()&right.keys()):
            p=peaks[t][j]
            l,r=peaks[t-1][left[j]],peaks[t+1][right[j]]
            if min(p[2],l[2],r[2])<180 or np.mean([p[2],l[2],r[2]])<212:continue
            if np.linalg.norm((l[:2]+r[:2]-2*p[:2])*METRES)>1.95:continue
            keep.append(p)
        if keep:result[t]=np.array(keep)
    return result


def layers(base,peaks,feet=None,*,strict=True):
    result=[]
    for t,(current,scan) in enumerate(zip(base,peaks)):
        p=current[:,:2]*METRES
        q=current[:,2].astype(int)
        direct=np.isin(q,DIRECT)
        radar=scan[:,:2]*METRES
        match=links(p,radar,1.65)
        seen={i for i,j in match}
        claimed={j for i,j in match}
        cam=np.asarray(feet[t] if feet else [],float).reshape(-1,2)*METRES
        bodies=links(p,cam,1.38)
        used={j for _,j in bodies}
        corroborated={j:i for j,i in links(radar,cam,2.) if i not in used}
        # A direct foot stays the preferred location even if the HUD lags.
        scores=np.array([0,4.1,.84,4.5,4.2,.33,.62,.12])[q]
        for i in seen:scores[i]+=2.6
        for i,_ in bodies:scores[i]+=3.
        occupied=cdist(p,p)
        np.fill_diagonal(occupied,np.inf)
        for i,j in zip(*np.where(np.triu(occupied<1.38,1))):
            if i in seen and j in seen:continue
            low=i if scores[i]<scores[j] else j
            if direct[low]:continue
            scores[low]-=3.4*(1.38-occupied[i,j])
        extra=[k for k,x in enumerate(radar)
               if k not in claimed and np.min(np.linalg.norm(p-x,axis=1))>1.55]
        if extra and 0<t<len(peaks)-1:
            points=[cam[corroborated[j]] if j in corroborated else radar[j] for j in extra]
            p=np.vstack([p,points])
            scores=np.r_[scores,[7.8 if j in corroborated else 3.8+(scan[j,2]-210)/50. for j in extra]]
        if 0<t<len(peaks)-1:
            unclaimed=[k for k,x in enumerate(cam) if k not in used
                       and np.min(np.linalg.norm(p-x,axis=1))>1.8]
            if unclaimed:
                p=np.vstack([p,cam[unclaimed]])
                scores=np.r_[scores,np.full(len(unclaimed),3.7)]
        # A strong constraint keeps every camera and peer measurement. A
        # separate hypothesis can question an isolated, uncorroborated HUD dot.
        fixed=direct.copy()
        if not strict:
            for i in np.flatnonzero(q==1):
                if i not in seen and all(i!=j for j,_ in bodies):fixed[i]=False
        result.append((p,scores,np.r_[fixed,np.zeros(len(p)-11,bool)]))
    return result


def cover(observations):
    """Optional internal nodes use a self edge. Endpoints are mandatory.

    Left and right capacity of one gives each chosen detection exactly one
    predecessor and one successor. All other edges advance in time, so no
    disconnected cycles are possible.
    """
    if len(observations)<2:return
    sizes=np.array([len(row[0]) for row in observations],dtype=int)
    if sizes[0]!=11 or sizes[-1]!=11:raise ValueError("unlocked boundaries")
    offsets=np.cumsum(np.r_[0,sizes])
    n=int(offsets[-1]-11)
    unused=np.arange(11,n)
    mandatory=np.concatenate([row[2] for row in observations])
    rows=[unused];cols=[unused-11];values=[12.+mandatory[unused]*500.]
    for i,(p,_,_) in enumerate(observations[:-1]):
        for step in (1,2,3,4,6,9,12):
            if i+step>=len(observations):break
            q,scores,_=observations[i+step]
            d=cdist(p,q)
            ok=d<=(3.001 if step==1 else 2.08*step)
            if step>4:
                ok[:11,:11]=False
            ii,jj=np.where(ok)
            speed=d[ii,jj]/step
            # Keep the primary assignment as a feasible path in every layer.
            switch=(ii!=jj)&(ii<11)&(jj<11)
            cost=(12.-scores[jj]+step*(.25*speed**2+2.3*np.maximum(0,speed-1.6)**2)
                  +1.9*switch+1.0*(step-1))
            rows.append(ii+offsets[i]);cols.append(jj+offsets[i+step]-11);values.append(cost)
    # Quantize to integer millipoints for deterministic ties at detector resolution.
    graph=coo_matrix((np.rint(np.concatenate(values)*1000),(np.concatenate(rows),np.concatenate(cols))),
                     shape=(n,n)).tocsr()
    try:
        row,col=min_weight_full_bipartite_matching(graph)
    except ValueError:return
    next_id=np.empty(n,int)
    next_id[row]=col+11
    nodes=np.full((len(sizes),11),-1,int)
    path=np.empty((len(sizes),11,2))
    for k in range(11):
        u=k
        while True:
            i=int(offsets.searchsorted(u,side="right")-1)
            j=u-offsets[i]
            path[i,k]=observations[i][0][j]
            nodes[i,k]=j
            if i==len(sizes)-1:break
            if next_id[u]<=u:raise ValueError("non-forward team path")
            u=next_id[u]
        valid=np.flatnonzero(nodes[:,k]>=0)
        for dim in (0,1):
            path[:,k,dim]=np.interp(np.arange(len(sizes)),valid,path[valid,k,dim])
    return nodes,path


def risk(base):
    x=base[:,:,:2]*METRES
    i,j=np.triu_indices(11,1)
    d=np.linalg.norm(x[:,i]-x[:,j],axis=2)
    duplicate=(d<.99)&(~np.isin(base[:,i,2],DIRECT)|~np.isin(base[:,j,2],DIRECT))
    return duplicate


def windows(fs,team):
    for lo,hi in shots(fs):
        if hi-lo<10:continue
        base=np.asarray([[p[1:4] for p in f[team]] for f in fs[lo:hi]])
        risked=risk(base)
        spans=[]
        for k in np.flatnonzero(risked.sum(0)>=2):
            ts=np.flatnonzero(risked[:,k])
            for group in np.split(ts,np.where(np.diff(ts)>5)[0]+1):
                if len(group)<2:continue
                a,b=max(1,int(group[0])-45),min(hi-lo-1,int(group[-1])+46)
                if b-a>9:spans.append((lo+a,lo+b))
        merged=[]
        for a,b in sorted(spans):
            if merged and a<=merged[-1][1] and b-merged[-1][0]<=175:
                merged[-1]=(merged[-1][0],max(merged[-1][1],b))
            else:merged.append((a,b))
        yield from merged
def collision(x):
    i,j=np.triu_indices(11,1)
    return int(np.sum(np.linalg.norm(x[:,i]-x[:,j],axis=2)<.68))



def matches(path,checks):
    count=0
    for i,w,p in checks:
        if not (0<=i<len(path)-1 and 0<w<1):raise ValueError("unbound intermediate camera")
        count+=len(links(path[i]*(1-w)+path[i+1]*w,np.asarray(p,float)*METRES,1.15))
    return count


def impact(base,nodes,path,radar,feet,checks):
    """Check all measured bodies, unused HUD traces and intervening frames."""
    old=base[:,:,:2]*METRES
    gain=cam_gain=0
    lost=[]
    paired=set()
    for i,(l,r,peaks) in enumerate(zip(old,path,radar)):
        a=len(links(l,peaks[:,:2]*METRES,1.7))
        b=len(links(r,peaks[:,:2]*METRES,1.7))
        gain+=b-a
        cam=np.asarray(feet[i],float).reshape(-1,2)*METRES
        extra=len(links(r,cam,1.35))-len(links(l,cam,1.35))
        cam_gain+=extra
        if extra>0 and b>a:paired.add(i)
        for k in np.flatnonzero(np.isin(base[i,:,2],DIRECT)):
            if k not in nodes[i]:
                if base[i,k,2]!=1:return
                if len(peaks) and np.min(np.linalg.norm(peaks[:,:2]*METRES-l[k],axis=1))<1.6:return
                lost.append([i,int(k)])
    before=collision(old)
    after=collision(path)
    if (after>=before or before<3 or len(paired)<3 or gain<4 or cam_gain<4
            or len(lost)>min(4,gain//6) or any(t+1==u and k==p for (t,k),(u,p) in zip(lost,lost[1:]))):
        return
    pre=matches(old,checks)
    post=matches(path,checks)
    if post<pre+max(3,.55*cam_gain):return
    velocity=np.linalg.norm(np.diff(path,axis=0),axis=2)
    if velocity.max()>2.998:return
    # Excessive changes in heading are evidence of a path switch.
    diff=np.linalg.norm(np.diff(path,axis=0,n=2),axis=2)
    reference=np.linalg.norm(np.diff(old,axis=0,n=2),axis=2)
    if (diff>2.7).sum()>(reference>2.7).sum()+2 or diff.max()>max(4.4,reference.max()+.1):return
    return dict(gain=gain,feet=cam_gain,paired=len(paired),aside=lost,
                before=pre,after=post,collisions=[before,after],exit=nodes[-1].tolist())


def solve(frames,proof):
    a,b,s=proof["start"],proof["end"],proof["side"]
    if (s not in (0,1) or not 0<=a<b<=len(frames) or len(proof["feet"])!=b-a or
            len(proof["signals"])!=b-a or any(not f["live"] or f["cut"] for f in frames[a:b])):
        raise ValueError("unbound team window")
    base=np.array([[p[1:4] for p in f[SIDES[s]]] for f in frames[a:b]],float)
    radar=hypotheses(proof["signals"],s)
    feet=proof["feet"]
    for strict in (True,False):
        views=layers(base,radar,feet,strict=strict)
        if sum(len(p)-11 for p,*_ in views)<5:return
        proposal=cover(views)
        if proposal is None:continue
        nodes,path=proposal
        report=impact(base,nodes,path,radar,feet,proof["checks"])
        if report is None:continue
        return nodes,path,report


def apply(frames,proof,proposal):
    """A changed permutation is anonymous. Break identity on every changed edge.

    The physical positions after the window are identical up to ordering. A
    crossing never establishes that an identity emerged from a particular exit.
    """
    from .state_motion import measure
    from .state_reset_links import solve as solve_reset
    nodes,path,report=proposal
    a,b,s=proof["start"],proof["end"],proof["side"]
    key=SIDES[s]
    offset=11*s
    stop=b
    if report["exit"]!=list(range(11)):
        while stop<len(frames) and frames[stop]["live"] and not frames[stop]["cut"]:stop+=1
    last=stop+int(stop<len(frames) and bool(frames[stop].get("reset_flow")))
    if any(f.get("team_prior") for f in frames[a:last]):return False
    copy=frames.copy()
    for t in range(a,last):
        f=frames[t]
        g=f.copy()
        prior={k:f[k] for k in ("team","other","motion30","reset_link","reset_flow") if k in f}
        g["team_prior"]=prior
        copy[t]=g
        if t==a:
            g["team_proof"]=proof
            g["team_check"]=report
        if t==stop:
            link=solve_reset(copy,t,g["reset_flow"])
            if link:g["reset_link"]=link
            else:
                g.pop("reset_link",None)
                g.pop("reset_flow",None)
            continue
        indices=nodes[min(t-a,len(nodes)-1)]
        post=nodes[min(t-a+1,len(nodes)-1)]
        players=[]
        current={i-offset:v for i,v in f.get("motion30",())}
        motion=[[i+offset,v] for i,v in current.items() if not 0<=i<11]
        barrier=[]
        for j,k in enumerate(indices):
            if 0<=k<11:
                p=f[key][k].copy()
                if p[0]==-100-k:p[0]=-100-j
                if k==post[j] and k in current:motion.append([offset+j,current[k]])
            else:
                p=[-100-j,*(path[t-a,j]/METRES).round(3).tolist(),6,a]
            if ((t<b and k!=j) or (t==b and report["exit"][j]!=j) or
                    (t>a and indices[j]!=nodes[min(t-a-1,len(nodes)-1),j])):
                barrier.append(j+offset)
            players.append(p)
        if len(set(p[0] for p in players))!=11:return False
        if barrier:g["track_dispute"]=barrier
        g[key]=players
        if "motion30" in f:g["motion30"]=motion
    before=measure(frames[a-1:b])
    after=measure(copy[a-1:b])
    if after["player_jumps"] or after["overlap"]>=before["overlap"]:return False
    frames[a:last]=copy[a:last]
    return True


def recover(fs,rows,model,kits,peaks):
    stats=Counter()
    if kits is None:return stats
    candidates=[]
    for side,key in enumerate(SIDES):
        for a,b in windows(fs,key):
            if any(f.get("review_phase") or f.get("goal_region") for f in fs[a:b]):continue
            stats["checked"]+=1
            proof=collect(fs,rows,model,kits,peaks,side,a,b)
            result=solve(fs,proof)
            if result is None:continue
            stats["proposed"]+=1
            report=result[-1]
            score=(report["after"]-report["before"]+report["gain"]-len(report["aside"])*2)
            candidates.append((score,proof,result))
    for score,proof,result in sorted(candidates,key=lambda v:-v[0]):
        if not apply(fs,proof,result):continue
        report=result[-1]
        stats.update(accepted=1,feet=report["feet"],radar=report["gain"],
                     aside=len(report["aside"]),intermediate=report["after"]-report["before"])
    return stats


def restore_and_check(frames):
    if not any("team_prior" in f or "team_proof" in f or "track_dispute" in f for f in frames):return frames
    base=[]
    proofs=[]
    for t,f in enumerate(frames):
        if "team_proof" in f:
            if f["team_proof"]["start"]!=t:raise ValueError("unbound team proof")
            proofs.append(f["team_proof"])
        if "team_prior" in f:
            f=f.copy()
            prior=f.pop("team_prior")
            for k in ("team","other","motion30","reset_link","reset_flow","team_proof","team_check","track_dispute"):
                f.pop(k,None)
            f.update(prior)
        base.append(f)
    replay=base.copy()
    for proof in proofs:
        proposal=solve(replay,proof)
        if not proposal or not apply(replay,proof,proposal):raise ValueError("insufficient team evidence")
    if replay!=frames:raise ValueError("team solution was altered")
    return base
