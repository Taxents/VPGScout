"""Associate anonymous pitch, keeper and HUD evidence without sorting mid-shot."""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from . import field
from .ball import ground
from .timeline import RADAR, CAMERA, REFERENCE, ESTIMATE, ORIGIN, SCALE
from .smoother import commit, runs


def field_rows(track,obs,*,appearance=None):
    """Prefer a measured foot before falling back to an off-screen HUD dot.

    Camera-only players can survive a disappearing radar. The nearby HUD
    and camera measurements of one foot never furnish two independent people.
    """
    from .kits import classify
    from .keepers import protected_glyphs
    from .exterior import exterior
    from .registration import trusted_radar
    bodies=obs.bodies
    uv=ground(bodies[:,:,:2],track.pose()[:,None,:]).astype(np.float32)
    good=((bodies[:,:,3]>.34)&(uv[:,:,0]>-1)&(uv[:,:,0]<106)&
          (uv[:,:,1]>-1)&(uv[:,:,1]<69)&(track.camera[:,3:4]<1.9))
    hud=trusted_radar(track,obs.radar)
    shirts,kits,pointers,strong=classify(track,obs,uv,good,hud,with_strength=True,appearance=appearance)
    keepers=protected_glyphs(track,hud)
    if track.meta.get("formation_resets") and obs.edge_ball is not None:
        observed=exterior(track,obs,hud,uv,good,shirts,kits,pointers)
        kits[observed]=4
        good|=observed
    live=track.live
    fused=field.fuse(live,uv,bodies[:,:,3],hud,keepers,good,shirts,kits,pointers,strong)
    if fused is not None:
        yield from fused
        return
    for t,radar in enumerate(hud):
        if not live[t]:
            yield None
            continue
        active=radar[:,2:4].max(1)>127
        r=radar[active]
        side=r[:,2:4].argmax(1)
        p=(r[:,:2]-ORIGIN)*SCALE
        quality=r[:,2:4].max(1).astype(float)/255
        data=np.empty((len(r)+32,6),float)
        data[:len(r),:2]=p
        data[:len(r),2]=quality
        data[:len(r),3]=RADAR
        data[:len(r),4]=-1
        data[:len(r),5]=side
        idx=np.flatnonzero(good[t])
        count=len(r)
        if len(idx):
            measured=shirts[t,idx]
            pointed=pointers[t,idx]
            conf=bodies[t,idx,3]
            extra=(measured>=0)&((conf>.55)|((conf>.40)&pointed))
            if len(p):
                dist=cdist(p,uv[t,idx])
                conflict=(measured[None]>=0)&(measured[None]!=side[:,None])
                protected=keepers[t,active]
                if protected.any():
                    # Preserve a repeated, isolated box trajectory in the
                    # presence of a conflicting shirt. No account is inferred.
                    eligible=protected[:,None]&conflict&(dist<1.6)
                    eligible&=((dist<1.8).sum(1)==1)[:,None]&((dist<1.95).sum(0)==1)
                    conflict[eligible]=False
                else:
                    eligible=None
                cost=np.where((dist<=2.1)&~conflict,
                              dist+.26*(1.-quality[:,None])+.24*(1.-conf[None,:]),8.)
                i,k=linear_sum_assignment(cost)
                keep=cost[i,k]<8.
                i,k=i[keep],k[keep]
                extra[k]=False
                data[i,:2]=uv[t,idx[k]]
                data[i,2]=np.maximum(quality[i],conf[k])
                data[i,3]=CAMERA
                data[i,4]=kits[t,idx[k]]
                if eligible is not None:
                    data[i[eligible[i,k]],4]=3
                # The shape reader can call a coloured disc a triangle for
                # many consecutive frames. Where a single isolated foot and
                # an unclaimed glyph coincide, prefer a clearly distinct kit.
                # Never create two bodies or transfer a name over the conflict.
                same=(side[:,None]==measured[None])
                close=dist<1.15
                free=(data[:len(r),3]==RADAR)
                replace=(extra & strong[t,idx] & (close.sum(0)==1) &
                         ~((dist<1.9)&same).any(0))
                if replace.any():
                    ii,kk=np.nonzero(close & free[:,None] & replace[None] &
                                     ((dist<1.65).sum(1)==1)[:,None])
                    data[ii,:2]=uv[t,idx[kk]]
                    data[ii,2]=conf[kk]
                    data[ii,3]=CAMERA
                    data[ii,4]=3  # contradictory glyph, measured anonymous body
                    data[ii,5]=measured[kk]
                    extra[kk]=False
                # A second player in a close duel needs their own body. An
                # unmatched radar peak does not corroborate two people.
                extra&=~(((dist<1.2)&same)|((dist<.65)&(~pointed[None]|free[:,None]))).any(0)
            if extra.any():
                take=idx[extra]
                stop=count+len(take)
                data[count:stop,:2]=uv[t,take]
                data[count:stop,2]=np.minimum(.98,conf[extra]*.92+.10*pointed[extra])
                data[count:stop,3]=CAMERA
                data[count:stop,4]=kits[t,take]
                data[count:stop,5]=measured[extra]
                count=stop
        row=data[:count]
        yield row[row[:,5]==0,:5],row[row[:,5]==1,:5]


def rank_evidence(rows):
    """Reward sustained observations and downweight solitary HUD clutter."""
    out = []
    for i,chunk in enumerate(rows):
        if chunk is None:
            out.append(None)
            continue
        accepted = []
        for side in (0,1):
            p = chunk[side].copy()
            if not len(p):
                accepted.append(p)
                continue
            support = np.zeros(len(p))
            for j in (i-1,i+1):
                if 0<=j<len(rows) and rows[j] is not None and len(rows[j][side]):
                    dist = cdist(p[:,:2],rows[j][side][:,:2])
                    support += np.maximum(0,1-dist.min(1)/3.2)
            p[:,2] = .72*p[:,2] + .14*support
            order = np.argsort(-p[:,2],kind="stable")
            order = order[p[order,2] >= .51]
            dup = cdist(p[order,:2],p[order,:2]) < .55
            keep = order[~np.tril(dup,-1).any(1)][:11]
            accepted.append(p[keep])
        out.append(tuple(accepted))
    return out


def _assign(track, side, begin, rows):
    state = np.full((11,2),np.nan)
    velocity = np.zeros((11,2))
    age = np.full(11,10_000,np.int32)
    allocated = np.zeros(11,bool)
    base = side*11
    for i,pair in enumerate(rows):
        t = begin+i
        data = pair[side]
        if not len(data):
            age += 1
            continue
        p = data[:,:2]
        ids = np.flatnonzero(allocated)
        used = np.zeros(len(p),bool)
        assignments = []
        if len(ids):
            dt = age[ids]+1
            pred = state[ids]+velocity[ids]*np.minimum(dt,3)[:,None]
            distance = cdist(pred,p)
            reach = cdist(state[ids],p)
            limits = np.minimum(126.,1.4+1.58*dt)
            scale = np.minimum(8.,np.sqrt(dt))
            cost = (distance+.10*reach)/scale[:,None]-.4*data[:,2]
            # An absent track can reappear outside the short innovation gate.
            # Pay a staleness cost, and break identity continuity on re-entry.
            cost += .16*np.minimum(dt,16)[:,None]
            cost[(reach>limits[:,None])|(distance>(2.18+dt*1.4)[:,None])] = 1000
            # Missing for longer must not let a stale track buy the next
            # detection off a still-visible player.
            blank = np.full((len(ids),len(ids)),9.)
            a,b = linear_sum_assignment(np.column_stack((cost,blank)))
            for r,k in zip(a,b,strict=True):
                if k>=len(p) or cost[r,k]>=1000:
                    continue
                idx = ids[r]
                assignments.append((idx,k))
                used[k] = True
                # Crossings remain anonymous until a new direct cue.
                if (dt[r]>8 or np.sum(abs(cost[:,k]-cost[r,k])<.52)>1 or
                        np.sum(abs(cost[r]-cost[r,k])<.52)>1):
                    track.disputes[t] |= 1<<(idx+base)
        vacant = np.flatnonzero(~allocated)
        extras = np.flatnonzero(~used)
        # Lexicographic coordinates set the shot-start reference order exactly once.
        order = np.lexsort((p[extras,1],p[extras,0]))
        assignments.extend(zip(vacant,extras[order]))
        age += 1
        for idx,k in assignments:
            if allocated[idx]:
                velocity[idx] = (.45*velocity[idx]+.55*(p[k]-state[idx])/max(1,age[idx]))
            state[idx] = p[k]
            age[idx] = 0
            allocated[idx] = True
            track.xy[t,base+idx] = p[k]
            track.source[t,base+idx] = int(data[k,3])
            track.sigma[t,base+idx] = max(3,round(16*(1-data[k,2])))
            if data[k,4]==4:
                track.sigma[t,base+idx]=max(12,track.sigma[t,base+idx])
            if data[k,4]>=3 or data[k,4]==1-side:
                track.disputes[t] |= 1<<(idx+base)


def uncertainty(track):
    """A precise image measurement inherits its camera's world uncertainty."""
    measured=track.source[:,:22]==CAMERA
    valid=np.isfinite(track.camera[:,3])
    sigma=track.sigma[:,:22]
    bound=np.zeros(len(measured),np.uint8)
    bound[valid]=np.clip(np.ceil(track.camera[valid,3]*10.),0,254)
    np.maximum(sigma,bound[:,None],out=sigma,where=measured)
    # Match the fresh identity evidence gate. A field-only pose can describe
    # an anonymous body without carrying a name through the camera re-entry.
    i,j=np.nonzero(measured & (~valid|(track.camera[:,3]>1.45))[:,None])
    np.bitwise_or.at(track.disputes,i,(1<<j).astype(np.uint32))


def associate(track, observations, *, appearance=None):
    from concurrent.futures import ThreadPoolExecutor
    from .formations import apply, remove_ghosts

    intervals = apply(track, observations)
    rows = list(field_rows(track,observations,appearance=appearance))
    remove_ghosts(rows, intervals)
    cuts = np.flatnonzero(track.boundaries)
    compiled = field.native() is not None
    track.meta["association"] = "disjoint_flow" if compiled else "local"
    live = track.live
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix="field") as worker:
        for start,stop in zip(cuts,np.r_[cuts[1:],len(rows)],strict=True):
            if not live[start]:
                continue
            shot = rows[start:stop]
            if compiled and 60<=len(shot)<=3600:
                # ctypes releases the GIL. Limit the live graph size and keep
                # timeline writes serial so concurrent sides cannot lose flags.
                other = worker.submit(field.select,shot,1)
                first = field.select(shot,0)
                second = other.result()
                field.emit(track,int(start),0,first)
                field.emit(track,int(start),1,second)
            elif compiled and len(shot)<=12000:
                for side in (0,1):
                    field.assign(track,int(start),shot,side)
            else:
                ranked = rank_evidence(shot)
                for side in (0,1):
                    _assign(track,side,int(start),ranked)
    uncertainty(track)
    if appearance is not None:
        # A veto before optimisation would reassign unrelated measured
        # bodies. Withdraw only the exact footprint chosen by the graph.
        from .officials import quarantine
        appearance.withheld = quarantine(track,appearance.objections)
    return track


def _extend(track,slot,lo,hi,direction,available,anchor,boundaries):
    """Walk inward from one verified flank until evidence becomes ambiguous."""
    xy = track.xy
    prior = xy[anchor,slot].copy()
    speed = np.zeros(2)
    back = anchor-direction
    if (0<=back<len(xy) and not boundaries[max(anchor,back)]
            and 0<track.source[back,slot]<REFERENCE):
        speed = np.clip(prior-xy[back,slot],-1.,1.)
    result = {}
    gap = 0
    side = slot//11
    for i in (range(lo,hi) if direction==1 else range(hi-1,lo-1,-1)):
        gap += 1
        if gap>3:
            break
        a = available.get((i,side))
        if a is None or not len(a):
            continue
        pred = prior+speed*gap
        d = np.linalg.norm(a[:,:2]-pred,axis=1)
        movement = np.linalg.norm(a[:,:2]-prior,axis=1)
        score = d + .18*movement + .75*(1-a[:,2])
        k = int(score.argmin())
        if (d[k]>1.65+.65*gap or movement[k]>2.5*gap or
                (len(score)>1 and np.partition(score,1)[1]-score[k]<.8)):
            continue
        pos = a[k,:2]
        speed = .45*speed + .55*(pos-prior)/gap
        prior = pos
        gap = 0
        result[i] = (pos,a[k,2])
    return result


def recover(track, obs):
    """Recover unmatched observations without moving any existing sample."""
    supported = track.supported
    target = ~supported[:,:22]&track.live[:,None]
    which = np.flatnonzero(target.any(1))
    if not len(which):
        return track
    # Keep neighbouring rows to identify kits. The local view does not change
    # past assignments or fit any global model.
    available = {}
    for i,pair in enumerate(field_rows(track,obs)):
        if pair is None or not target[i].any():
            continue
        for s in (0,1):
            group = slice(s*11,s*11+11)
            data = pair[s]
            if not len(data):
                continue
            existing = track.xy[i,group][supported[i,group]]
            valid = (data[:,2]>=.7)&((data[:,4]<0)|(data[:,4]==2)|(data[:,4]==s))
            if len(existing):
                valid &= cdist(data[:,:2],existing).min(1)>1.7
            available[i,s] = data[valid]
    boundaries = track.boundaries
    for j in range(22):
        for start,end in runs(target[:,j]):
            splits = np.r_[start, np.flatnonzero(boundaries[start+1:end])+start+1, end]
            for a,b in zip(splits[:-1],splits[1:],strict=True):
                left = a>0 and not boundaries[a] and supported[a-1,j]
                right = b<len(track.pts) and not boundaries[b] and supported[b,j]
                if not left and not right:
                    continue
                f = _extend(track,j,a,b,1,available,a-1,boundaries) if left else {}
                g = _extend(track,j,a,b,-1,available,b,boundaries) if right else {}
                disputed = {i for i in f.keys()&g.keys() if np.linalg.norm(f[i][0]-g[i][0])>1.3}
                if disputed:
                    continue
                linked = {**g,**f}
                if len(linked)<2:
                    continue
                t = np.array(sorted(linked))
                for part in np.split(t,np.flatnonzero(np.diff(t)>2)+1):
                    if len(part)<2 or np.mean([linked[i][1] for i in part])<.775:
                        continue
                    u,v = int(part[0]),int(part[-1]+1)
                    if u>a+1 and v<b-1:
                        continue
                    z = np.stack([linked[i][0] for i in part])
                    path = np.column_stack([np.interp(np.arange(u,v),part,z[:,k]) for k in (0,1)])
                    commit(track,j,u,v,path,np.full(len(path),1.2),u,v-1,3)
    return track
