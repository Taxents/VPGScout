"""Recover short, unambiguous sections inside an otherwise broken player path.

The original global solution is fixed wherever it has evidence. Extra readings
can influence only weak positions. All distances are in pitch metres.
"""
from collections import defaultdict
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import METRES
from .state_hud import read
from .state_observations import pairs


def extra_views(a,b,peaks,alternate,shift):
    result=[]
    for t in range(a,b):
        raw=[]
        if peaks is not None:
            for p in peaks[t]:
                if (max(p[2:4])>=220 and abs(int(p[2])-int(p[3]))>=80 and
                    12<=p[0]<=210 and 9<=p[1]<=119):
                    raw.append([int(p[0]),int(p[1]),int(p[3]>p[2]),int(max(p[2:4]))])
        peer=[]
        if alternate is not None:
            hud=read(alternate,t,[1,0])
            for x,y,s,q,h in hud:
                if s==2:continue
                u,v=np.array([x,y])/METRES+shift
                if 12<=u<=210 and 9<=v<=119:
                    peer.append([round(float(u),3),round(float(v),3),int(s),int(q),int(h)])
        result.append([raw,peer])
    return result


def candidates(main,extras):
    # Keep pitch locations when both the HUD and camera see the same player.
    # source 0 camera, 1 primary radar, 2 specialist detector, 3 second feed
    rows=np.column_stack([main,np.where(main[:,3]<=100,0,1)])
    for source,data in enumerate(extras,2):
        if not data:continue
        d=np.asarray(data,float)
        d[:,:2]*=METRES
        if source==2:d=np.column_stack([d,np.ones(len(d))])
        matches=pairs(cdist(d[:,:2],main[:,:2]),1.65)
        agree=[i for i,k in matches if main[k,2]==d[i,2]]
        if len(agree)<6 or len(agree)<.78*len(matches) or len(set(d[agree,2]))<2:continue
        # A second detector on the same broadcast is not an independent vote.
        add=d[cdist(d[:,:2],rows[:,:2]).min(1)>1.45]
        if len(add):rows=np.vstack([rows,np.column_stack([add,np.full(len(add),source)])])
    return rows


def associations(pos,weak,readings):
    """Only reciprocal matches with a separation margin can enter a track."""
    accepted=defaultdict(list)
    for i,d in enumerate(readings):
        if not len(d):continue
        cost=cdist(pos[i],d[:,:2])
        cost[(d[:,2]!=-1)&(np.arange(22)[:,None]//11!=d[:,2])]=1e4
        for j,k in pairs(cost,3.3):
            if not weak[i,j]:continue
            anon=d[k,2]==-1
            near=cost[j,k]
            if near>(1.95 if anon else 3.3):continue
            if np.delete(cost[:,k],j).min()<near+(.92 if anon else .65):continue
            if np.delete(cost[j],k).min(initial=1e4)<near+.45:continue
            if np.min(cost[~weak[i],k],initial=1e4)<1.65:continue
            accepted[j].append((i,k))
    return accepted


def sections(records,readings):
    run=[]
    for i,k in records:
        if run:
            t,m=run[-1]
            if i!=t+1 or np.linalg.norm(readings[t][m,:2]-readings[i][k,:2])>2.15:
                if len(run)>=3:yield run
                run=[]
        run.append((i,k))
    if len(run)>=3:yield run


def nearby(xy,j,start,end):
    mates=[k for k in range(j//11*11,j//11*11+11) if k!=j]
    dr=xy[start:end,j,None]-xy[start:end,mates]
    diff=np.diff(dr,axis=0)
    u=np.clip(-(dr[:-1]*diff).sum(2)/np.maximum((diff**2).sum(2),1e-8),0,1)
    return np.linalg.norm(dr[:-1]+u[:,:,None]*diff,axis=2)


def solve(path,weak,sensors,extra,team_anchors):
    """Constrained local smoothing with the two exterior positions fixed."""
    views=[candidates(d,e) for d,e in zip(sensors,extra)]
    result=path.copy()
    records=associations(path[1:-1],weak,views)
    supports={}
    for j in sorted(records):
        for run in sections(records[j],views):
            ids=np.array([i for i,k in run])
            m=np.array([views[i][k] for i,k in run])
            if np.median(np.linalg.norm(m[:,:2]-path[ids+1,j],axis=1))>2.3:continue
            # For an anonymous HUD, require the same slot to be observed
            # on a nearby boundary and consistently isolated from both teams.
            if (m[:,2]==-1).any():
                if not team_anchors[j]:continue
                if len(run)<4 or np.max(np.linalg.norm(m[:,:2]-path[ids+1,j],axis=1))>1.55:continue
                if max(min(abs(i-t) for t in team_anchors[j]) for i in ids)>8:continue
            i0,i1=ids[0],ids[-1]+1
            old=result[i0:i1+2,j]
            target=old.copy()
            target[1:-1]=m[:,:2]
            # Curvature regularisation and a weak prior against large changes.
            D=np.diff(np.eye(len(old)),2,axis=0)
            A=D[:,1:-1]
            new=old.copy()
            new[1:-1]+=np.linalg.solve(1.18*np.eye(len(A))+1.1*A.T@A,
                            target[1:-1]-old[1:-1]-1.1*A.T@D@old)
            if np.max(np.linalg.norm(new[1:-1]-m[:,:2],axis=1))>1.25:continue
            if np.linalg.norm(np.diff(new,axis=0),axis=1).max()>2.65:continue
            before=nearby(result,j,i0,i1+2)
            temp=result.copy()
            temp[i0:i1+2,j]=new
            if np.any(nearby(temp,j,i0,i1+2)<np.minimum(.78,before)-1e-6):continue
            window=slice(max(0,i0-1),i1+3)
            def accel(p):return np.linalg.norm(np.diff(p[window,j],2,axis=0),axis=1)
            if accel(temp).max()>max(1.45,accel(result).max()):continue
            result=temp
            for i,k in run:
                supports[int(i),j]=[int(i0),int(i1),int(k),int(views[i][k,5])]
    from .state_runs import recover as join_runs
    return join_runs(result,weak,views,supports)


def taker(info,path,weak,supports,right,release):
    """Use a stationary then approaching flag trace only at a recorded reset.

    The team slot is anonymous. Its former dummy endpoints have no bearing
    on either side of the cut. The exit must independently locate the taker.
    """
    n=len(weak)
    if not info.get('original_cut') or info.get('transition') or not 15<=release<n:return
    choices=[]
    for side in range(2):
        team=range(11*side,11*side+11)
        free=[j for j in team if info['order'][j]<0 and weak[:,j].all()
              and not any(k==j for _,k in supports)]
        if len(free)!=1:continue
        j=free[0]
        xy=np.full((n,2),np.nan)
        keys=[]
        for i,(raw,_) in enumerate(info['supplement']):
            dots=[k for k,(x,y,s,q) in enumerate(raw) if s==side and
                  np.linalg.norm(([x,y]-np.array([14,11]))*METRES)<5]
            if len(dots)>1:break
            keys.append(dots[0] if dots else -1)
            if dots:xy[i]=raw[dots[0]][:2]*METRES
        if len(keys)!=n or min(keys[0],keys[-1])<0 or keys.count(-1)>1:continue
        if -1 in keys:
            i=keys.index(-1)
            xy[i]=(xy[i-1]+xy[i+1])/2
        if np.max(np.linalg.norm(np.diff(xy,axis=0),axis=1))>1.8:continue
        if np.max(np.linalg.norm(xy[:release//2]-xy[0],axis=1))>.85:continue
        if np.linalg.norm(xy[release]-[13,13]*METRES)>1.65 or xy[0,0]-xy[release,0]<1.4:continue
        if any(np.min(np.linalg.norm(path[1:-1,k]-xy,axis=1))<1.6 for k in team if k!=j):continue
        exits=[k for k in team if right[k,2] in (1,4) and
               np.linalg.norm(right[k,:2]*METRES-xy[-1])<2]
        if len(exits)==1:choices.append((j,xy,keys,right[exits[0],:2]*METRES))
    if len(choices)!=1:return
    j,xy,keys,end=choices[0]
    path[1:-1,j]=xy
    path[-1,j]=end
    for i,k in enumerate(keys):supports[i,j]=[0,n,k,4]


def evidence_ticks(a,j,record,supports):
    if record[3]==7:return [a+record[0]-1,a+record[1]]
    return [a+i for i in range(*record[:2]) if supports[i,j][2]>=0]


def bracket(path,weak,supports,anchors,reset):
    """Interpolate between measured locations, including a reordered exit.

    The radar may lose colour but retain the dot. Check its displacement
    against the independently measured ends. No estimate becomes an anchor.
    """
    n=len(weak)
    for j,ticks in anchors.items():
        team=np.arange(j//11*11,j//11*11+11)
        mates=team[team!=j]
        for l,r in zip(ticks,ticks[1:]):
            if l<0 and reset or not 2<=r-l<=8:continue
            ids=[i for i in range(l+1,r) if weak[i,j] and (i,j) not in supports]
            if not ids:continue
            segment=path[l+1:r+2,j]
            speed=np.linalg.norm(segment[-1]-segment[0])/(r-l)
            if speed>1.8:continue
            line=np.linspace(segment[0],segment[-1],len(segment))
            if np.linalg.norm(segment-line,axis=1).max()>1.55:continue
            if np.linalg.norm(np.diff(segment,axis=0),axis=1).max()>2.2:continue
            if nearby(path,j,l+1,r+2).min()<.95:continue
            if r==n:
                # The slot permutation is a hypothesis. Require an isolated
                # match in both directions at the exit where indices change.
                for u,v in ((n,n+1),(n+1,n)):
                    d=np.linalg.norm(path[u,j]-path[v,j])
                    if np.linalg.norm(path[u,j]-path[v,mates],axis=1).min()<d+.65:break
                else:
                    for i in ids:supports[i,j]=[l+1,r,-1,7]
                continue
            for i in ids:supports[i,j]=[l+1,r,-1,7]


def reconstruct(fs,info,path,sensors):
    """The audit rebuilds the same decision from recorded detector outputs."""
    from .state_hud import point
    a,b=info['span']
    sequence=np.array([[point(fs[t],j) for j in range(22)] for t in range(a-1,b+1)])
    anchors={}
    for j,k in enumerate(info['order']):
        anchors[j]=[i-1 for i in range(len(sequence)-1)
                    if sequence[i,j,2] in (1,4) and (i or info.get('transition') not in ('corner','restart'))]
        if k>=0 and sequence[-1,k,2] in (1,4):anchors[j].append(b-a)
    weak=sequence[1:-1,:,2]==7
    for i,f in enumerate(fs[a:b]):
        for key in f['fade'].get('local',{}):weak[i,int(key)]=True
    result,supports=solve(path,weak,sensors,info['supplement'],anchors)
    for f in fs[a:b]:
        if 'corner_flight' in f:
            taker(info,result,weak,supports,sequence[-1],f['corner_flight']['release']-a)
            break
    if info.get('box_players'):
        from .state_box_players import repair
        dots=[np.array(d) for d in info['dots'][1:-1]]
        repair(result,weak,dots,info['box_players'],supports)
    if 'flag_pairs' in info:
        from .state_flag_run import repair as flag_run
        flag_run(info,result,weak,supports)
    if info.get('bracket'):
        reset=info.get('transition') in ('corner','restart') or any(r[3]==4 for r in supports.values())
        bracket(result,weak,supports,anchors,reset)
    if info.get('residual_tracks'):
        from .state_residual_tracks import recover as residual
        exits=[j for j,ticks in anchors.items() if b-a in ticks]
        residual(result,weak,sensors,dict(info,exit_ids=exits),supports)
    return result,supports


def recover(fs,peaks,alternate,shift,stats,rows=None,kit=None):
    from .state_fades import combine,tracks,sweep
    from .state_players import slot
    from .state_hud import point
    for f in fs:
        info=f.get('fade',{}).get('proof')
        if not info:continue
        a,b=info['span']
        info['bracket']=True
        info['residual_tracks']=True
        info['supplement']=extra_views(a,b,peaks,alternate,shift)
        if rows is not None and any('corner_flight' in row for row in fs[a:b]):
            from .state_box_players import readings
            info['box_players']=readings(rows,a,b,kit)
            if info.get('transition')=='corner' and info.get('kick'):
                from .state_flag_run import collect
                info['flag_pairs']=collect(rows,a,info['kick'])
        sensors=[combine(np.array(d),c) for d,c in zip(info['dots'][1:-1],info['cameras'])]
        def players(t):return np.array([point(fs[t],j)[:2] for j in range(22)])*METRES
        left=sweep(players(b),sensors[::-1])[-1][0] if f['cut'] else players(a-1)
        path,hits,_=tracks(left,players(b),sensors)
        if info.get('transition')=='corner':
            from .state_corner_motion import shape
            shape(path,hits,info['peaks'],info.get('kick'))
            for h,t in enumerate(range(a,b)):
                for j in range(22):
                    if hits[h,j]<0 and slot(fs[t],j)[3]==7:
                        slot(fs[t],j)[1:3]=(path[h+1,j]/METRES).round(3).tolist()
        new,supports=reconstruct(fs,info,path,sensors)
        if info.get('box_players') or info.get('residual_tracks'):
            for i,row in enumerate(fs[a:b]):
                for j in range(22):
                    if (i,j) not in supports and slot(row,j)[3]==7:
                        slot(row,j)[1:3]=(new[i+1,j]/METRES).round(3).tolist()
        if any(v[3]==4 for v in supports.values()):
            f['cut']=True
            for row in fs[a:b]:
                if row['ball'][2]!=7:break
                row['fade']['previous_ball']=row['ball'][:]
                row['ball'][:2]=[13,13]
        for (i,j),record in supports.items():
            row=fs[a+i]
            p=slot(row,j)
            assert p[3]==7
            row['fade'].setdefault('local',{})[str(j)]=record
            p[1:4]=[*np.round(new[i+1,j]/METRES,3).tolist(),6]
            row['supports'][('team','other')[j//11]][str(p[0])]=evidence_ticks(a,j,record,supports)
            stats['local_player']+=1
