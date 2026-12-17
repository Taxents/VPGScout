"""Store measured sub-frame curvature alongside the 6 Hz review contract."""
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import ORIGIN,METRES,subpose
from .state_observations import pairs
from .state_graph import SIDES


def table(f):
    return np.array([p[1:4] for k in SIDES for p in f[k]]+[f['ball'][:3]],float)


def refine(fs,rows,cams,raw,kit,stats):
    # Solve four intermediate 30 Hz coordinates with fixed endpoints.
    # A curvature penalty limits the effect of noisy camera/radar readings.
    A=np.diff(np.eye(6),n=2,axis=0)[:,1:5]
    kernel=np.linalg.inv(np.eye(4)+1.2*A.T@A)
    for t,(a,b) in enumerate(zip(fs,fs[1:])):
        if not (a['live'] and b['live']) or b['cut'] or a.get('stop') or b.get('stop'):continue
        if t not in cams or t+1 not in cams or 5*t+6>=len(rows):continue
        start,end=table(a),table(b)
        eligible=(start[:,2]!=7)&(end[:,2]!=7)
        u=np.arange(1,5)[:,None,None]/5.
        line=((1-u)*start[:,:2]+u*end[:,:2]-ORIGIN)*METRES
        delta=np.zeros_like(line)
        hits=np.zeros((4,23),bool)
        for k in range(4):
            i=5*t+3+k
            cam=subpose(cams,fs,t,k+1)
            _,_,hud,bodies,_=rows[i]
            if bodies and kit is not None:
                body=np.asarray(bodies)
                xy=cam.ground(body[:,:2])
                colour=cdist(body[:,4:],kit)
                side=colour.argmin(axis=1)
                cost=cdist(line[k,:22],xy)
                cost[:,(body[:,3]<.72)|(np.abs(colour[:,1]-colour[:,0])<35)]=1e4
                cost[np.arange(22)[:,None]//11!=side]=1e4
                for j,v in pairs(cost,1.05):
                    if not eligible[j] or np.sum(cost[:,v]<1.4)>1:continue
                    delta[k,j]=xy[v]-line[k,j]
                    hits[k,j]=True
            if not eligible[22] or i not in raw:continue
            if a.get('goal_region') or b.get('goal_region'):continue
            if a.get('restart') or a.get('kick_view') or b.get('kick_view'):continue
            h1=a.get('flight3d',{}).get('z',0)
            h2=b.get('flight3d',{}).get('z',0)
            if not (h1 or h2) and any(f.get('air_projection') or f.get('cross_flight') for f in (a,b)):continue
            z=(h1*(4-k)+h2*(k+1))/5
            c=cam.centre
            proposed=[]
            for x,y,q,p in raw[i]:
                if q<.65 or p<.2:continue
                g=np.array([x,y])
                xy=g+(c[:2]-g)*z/c[2]
                diff=xy-line[k,22]
                cost=np.linalg.norm(diff)
                if cost<1.6:proposed.append((cost-.45*q-.65*p,diff))
            proposed.sort(key=lambda p:p[0])
            if not proposed or len(proposed)>1 and proposed[1][0]-proposed[0][0]<.3:continue
            delta[k,22]=proposed[0][1]
            hits[k,22]=True
        for j in np.flatnonzero(hits.sum(0)>=2):
            ball=j==22
            if any(f.get('keeper_release') and (ball or
                   f['keeper_release'][:2]==[SIDES[j//11],j%11]) for f in (a,b)):continue
            if not ball and min(start[j,2],end[j,2])>=5:continue
            if np.linalg.norm(np.diff(delta[hits[:,j],j],axis=0),axis=1).max()>(1.4 if ball else .8):continue
            adjustment=kernel@delta[:,j]*(.72 if ball else .46)
            if np.max(np.linalg.norm(adjustment,axis=1))<.055:continue
            xy=((line[:,j]+adjustment)/METRES+ORIGIN).round(3)
            if not ball:
                others=[v for v in range(j//11*11,j//11*11+11) if v!=j]
                if np.any(np.linalg.norm(line[:,others]-(xy[:,None]-ORIGIN)*METRES,axis=2)<.68):continue
            path=np.vstack([start[j,:2],xy,end[j,:2]])
            if np.max(np.linalg.norm(np.diff(path,axis=0)*METRES,axis=1))>(1.478 if ball else .598):continue
            a.setdefault('motion30',[]).append([int(j),xy.tolist()])
            line[:,j]=(xy-ORIGIN)*METRES
            stats['ball_curves' if ball else 'player_curves']+=1


def measure(frames):
    """Check all interpolated slots, including unknown guides, at 30 Hz."""
    stats=dict(ticks=0,steps=0,player_jumps=0,ball_jumps=0,overlap=0)
    for i,f in enumerate(frames):
        if not f['live']:continue
        start=table(f)
        if start.shape!=(23,3) or not np.isfinite(start).all():raise ValueError('Missing marker')
        stats['ticks']+=5
        samples=f.get('flight3d',{}).get('samples')
        if samples:
            end_frame=frames[i+1]
            xyz=np.array([[*f['ball'][:2],f['flight3d']['z']],*samples,
                          [*end_frame['ball'][:2],end_frame['flight3d']['z']]])
            if xyz.shape!=(6,3) or not np.isfinite(xyz).all():raise ValueError('Invalid flight samples')
            speed=np.linalg.norm(np.diff(xyz,axis=0)*[*METRES,1],axis=1)
            if speed.max()>1.48:raise ValueError('Flight discontinuity')
        if i+1==len(frames) or not frames[i+1]['live'] or frames[i+1]['cut']:continue
        end=table(frames[i+1])
        u=np.arange(6)[:,None,None]/5.
        path=(1-u)*start[:,:2]+u*end[:,:2]
        for j,row in f.get('motion30',()):path[1:5,j]=row
        if not np.isfinite(path).all():raise ValueError('Nonfinite curve')
        delta=np.linalg.norm(np.diff(path,axis=0)*METRES,axis=2)
        stats['steps']+=110
        stats['player_jumps']+=int((delta[:,:22]>.6002).sum())
        if 'contact_motion' in f or (not f.get('stop') and not frames[i+1].get('stop')):
            stats['ball_jumps']+=int((delta[:,22]>1.4803).sum())
        for s in (0,11):
            p=path[:5,s:s+11]*METRES
            stats['overlap']+=int(np.triu(np.sum((p[:,:,None]-p[:,None])**2,axis=-1)<.25,k=1).sum())
    return stats
