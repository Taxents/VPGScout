"""Display-only recovery of continuous play hidden by scoreboard fades."""
from itertools import groupby
import numpy as np
from scipy.spatial.distance import cdist
from scipy.optimize import linear_sum_assignment
from .state_geometry import METRES
from .state_hud import read,point
from .state_observations import pairs
from .replay_motion import distance,between


def evidence(rows,a,b,radar,raw=None,fs=None):
    # The complete video and the HUD must both continue across each join.
    motion=np.asarray([r[0] for r in rows[5*a-2:5*b+3]])
    if len(motion)!=5*(b-a)+5:return
    flow=[int(motion[:,2].min()),float(motion[:,3].max()),
          float(np.linalg.norm(motion[:,:2],axis=1).mean())]
    if flow[0]<20 or flow[1]>18:return
    dots=[]
    links=[]
    for t in range(a-1,b+1):
        d=read(rows,t,radar)
        p=d[d[:,2]!=2].round(6)
        if not 10<=len(p)<=30 and t not in (a-1,b):return
        if dots:
            q=dots[-1]
            cost=cdist(q[:,:2],p[:,:2])
            cost[q[:,2,None]!=p[:,2]]=1e3
            matches=pairs(cost,2.2)
            links.append(len(matches))
        dots.append(p)
    info=dict(span=[a,b],links=links,flow=flow)
    if min(links)>=10 and np.mean(links)>=13 and flow[0]>=42 and flow[1]<=11 and flow[2]>=.15:
        if max(map(len,dots))<=30:return dots,info
    if raw is None or radar is None or fs is None:return
    peaks=[gold(raw,t) for t in range(a,b)]
    if not peaks[0] or not fs[a]['cut']:return
    mode=transition(dots,links,flow,peaks,fs[b])
    if mode:
        info.update(transition=mode,peaks=peaks)
        return dots,info


def transition(dots,links,flow,peaks,right):
    # One edge can lose the radar completely during a restart animation.
    # Use the visible ball and independent positions after the fade.
    targets=[point(right,j)[:2] for j in range(22) if point(right,j)[2] in (1,3,4)]
    if not targets or min(links[1:-1],default=0)<9 or np.mean(links[1:-1])<13:return
    if len(pairs(cdist(dots[-2][:,:2],np.array(targets)*METRES),2.75))<8:return
    if not peaks[0] or any(p and p[2]<210 for p in peaks):return
    if links[0]>=13 and links[-1]<5 and flow[0]>=70 and flow[1]<10 and flow[2]>.15:
        if all(peaks) and distance(peaks[-1],right['ball'])<3:return 'exit'
    if links[0]>=5 or links[-1]<10:return
    if len(peaks)>=15:
        x,y=peaks[0][:2]
        if not (min(abs(x-14),abs(x-208))<4 and min(abs(y-11),abs(y-117))<4):return
        if sum(bool(p) and distance(p,peaks[0])<1.5 for p in peaks)<12:return
        if flow[0]>=20 and flow[1]<=18 and flow[2]>.15:return 'corner'
    if 3<=len(peaks)<=6 and all(peaks) and flow[0]>=85 and flow[1]<5:
        moving=cdist(dots[1][:,:2],dots[-2][:,:2]).min(1)>.25
        if moving.sum()>=5 and min(links[1:])>=18 and distance(peaks[-1],right['ball'])<1.5:
            return 'restart'


def pitch_first(rows,t,d,model,kit):
    """Associate persistent boot positions before using radar-only dots."""
    from .state_dual import bodies,solve_camera
    from .state_geometry import ORIGIN,pose
    from .state_transfer import feet
    if model is None or kit is None:return
    lens={k:model[k] for k in ('scale','ratio','lens')}
    fit=solve_camera(bodies(rows,t),d[:,:2]-ORIGIN*METRES,lens)
    if not fit or fit['mean']>1.05 or fit['n']<8:return
    cam=pose(model,(fit['scale'],fit['origin'],fit['n'],fit['mean']))
    if cam is None:return
    visible=feet(rows,t,cam,kit)
    if len(visible)<5:return
    cost=cdist(visible[:,:2],d[:,:2])
    cost[(d[:,2]!=-1)&(visible[:,2,None]!=d[:,2])]=1e3
    matches=pairs(cost,1.55)
    if len(matches)<5 or len({visible[i,2] for i,j in matches})<2:return
    return dict(n=int(fit['n']),error=float(fit['mean']),matches=matches,
                feet=visible.round(6).tolist(),pose=[*cam.xy.tolist(),cam.scale,cam.sigma])


def combine(d,cam):
    data=d.copy()
    if not cam:return data
    visible=np.array(cam['feet'])
    matched=set()
    for i,k in cam['matches']:
        data[k]=visible[i]
        matched.add(i)
    extra=[p for i,p in enumerate(visible) if i not in matched and
           np.min(np.linalg.norm(d[:,:2]-p[:2],axis=1))>1.65]
    return np.vstack([data,extra]) if extra else data


def sweep(origin,sequence):
    pos=origin.copy()
    velocity=np.zeros_like(pos)
    result=[]
    age=np.zeros(22)
    for d in sequence:
        predicted=pos+velocity
        cost=cdist(predicted,d[:,:2])
        cost[(d[:,2]!=-1)&(np.arange(22)[:,None]//11!=d[:,2])]=1e3
        cost[cdist(pos,d[:,:2])>2.65]=1e3
        hit=np.full(22,-1)
        for i,k in pairs(cost,2.55):
            if cost[i,k]>1.8 and age[i]>2:continue
            hit[i]=k
        new=np.clip(predicted,[11.5,8.5]*METRES,[210.5,119.5]*METRES)
        ok=hit>=0
        new[ok]=d[hit[ok],:2]
        velocity=.6*(new-pos)+.4*velocity
        velocity[~ok]*=.6
        age=np.where(ok,0,age+1)
        pos=new
        result.append((pos,hit))
    return result


def tracks(left,right,dots):
    candidates=[assignment(left,right,dots,partial) for partial in (True,False)]
    def score(candidate):
        path,hits,order=candidate
        # Compare crossings at the same five subframes as the renderer.
        xy=path[:-2,None]+np.arange(5)[None,:,None,None]*np.diff(path[:-1],axis=0)[:,None]/5
        close=0
        for side in (0,11):
            p=xy[:,:,side:side+11]
            close+=np.triu(np.sum((p[:,:,:,None]-p[:,:,None,:])**2,axis=-1)<.25,k=1).sum()
        return ((order<0).sum()>5 or (hits>=0).mean()<.36,close,-(hits>=0).sum())
    return min(candidates,key=score)


def assignment(left,right,dots,partial):
    # Independently solve from each boundary. Reconcile anonymous slot order
    # by the full paths, since the first frame after a fade can be renumbered.
    forward=sweep(left,dots)
    reverse=sweep(right,dots[::-1])[::-1]
    cost=np.mean([cdist(p,q) for (p,_),(q,_) in zip(forward,reverse)],axis=0)
    cost+=.25*(cdist(left,reverse[0][0])+cdist(forward[-1][0],right))
    cost[np.arange(22)[:,None]//11!=np.arange(22)//11]=1e4
    n=len(dots)
    # A dummy destination prevents a single missing endpoint from
    # displacing an entire row of otherwise matched teammates.
    if partial:
        cost[cdist(left,right)>2.95*(n+1)]=1e4
        cost=np.c_[cost,np.full_like(cost,10+.55*n)]
    _,order=linear_sum_assignment(cost)
    unmatched=order>=22
    order[unmatched]=np.flatnonzero(unmatched)
    result=np.empty((n+2,22,2))
    result[0]=left
    result[-1]=right[order]
    hits=np.full((n,22),-1)
    for i,((p,h),(q,k)) in enumerate(zip(forward,reverse)):
        good=(h>=0)&(h==k[order])
        hits[i,good]=h[good]
        u=(i+1)/(n+1)
        result[i+1]=p*(1-u)+q[order]*u
    # Reconnect missing or conflicting tracks with a chord between agreements.
    for j in range(22):
        anchors=[0,*(np.flatnonzero(hits[:,j]>=0)+1),n+1]
        for a,b in zip(anchors,anchors[1:]):
            if b==a+1:continue
            result[a+1:b,j]=np.linspace(result[a,j],result[b,j],b-a+1)[1:-1]
    # At a pre-existing reset a slot may have no physically reachable
    # counterpart. Keep its outgoing motion as an uncredited guide.
    lost=unmatched|(np.linalg.norm(np.diff(result,axis=0),axis=2).max(0)>2.97)
    if lost.any():
        hits[:,lost]=-1
        result[1:-1,lost]=np.array([p for p,h in forward])[:,lost]
        result[-1,lost]=result[-2,lost]
        order[lost]=-1
    return result,hits,order


def gold(raw,t):
    if raw is None or t>=len(raw):return
    values=[list(map(int,p[:2]))+[int(p[4])] for p in raw[t]
            if p[4]>=210 and 11<=p[0]<=211 and 8<=p[1]<=120]
    if len(values)==1:return values[0]


def balls(fs,raw,a,b,reset=False):
    # Include the weak tail before a scoreboard fade. A held last position
    # is otherwise enough to prevent the entire outgoing pass from joining.
    l=a-1
    while l>0 and fs[l]['ball'][2]==7 and not fs[l]['cut'] and fs[l-1]['live'] and not fs[l].get('stop') and a-l<15:l-=1
    r=b
    while r+1<len(fs) and fs[r]['ball'][2]==7 and fs[r+1]['live'] and not fs[r+1]['cut'] and not fs[r+1].get('stop') and r-b<15:r+=1
    if reset:l=a-1
    start=gold(raw,a)[:2] if reset else fs[l]['ball'][:2]
    end=fs[r]['ball'][:2]
    if distance(start,end)>7.32*(r-l):return
    peaks={t:p for t in range(l+1,r) if (p:=gold(raw,t))}
    anchors={l:start,r:end}
    for t,p in peaks.items():
        if not any(u in peaks and distance(p,peaks[u])<=6.5 for u in (t-1,t+1)):continue
        if distance(start,p)>7.32*(t-l) or distance(end,p)>7.32*(r-t):continue
        if any(distance(p,q)>7.32*abs(u-t) for u,q in anchors.items()):continue
        anchors[t]=p[:2]
    path={}
    ticks=sorted(anchors)
    for u,v in zip(ticks,ticks[1:]):
        for t in range(u+1,v+1):
            if t==r:continue
            xy=between(anchors[u],anchors[v],(t-u)/(v-u))
            path[t]=(xy,peaks[t] if t in anchors else None,[u,v])
    return path


def recover(fs,rows,radar,raw,stats,model=None,kit=None):
    if raw is not None and len(raw)!=len(fs):raise ValueError('Unbound radar timeline')
    spans=[list(g) for live,g in groupby(range(len(fs)),lambda t:fs[t]['live']) if not live]
    for span in spans:
        a,b=span[0],span[-1]+1
        if len(span)>54 or a<6 or b+6>len(fs):continue
        if not fs[b]['cut']:continue
        if not all(f['live'] for f in fs[a-3:a]+fs[b:b+3]):continue
        proof=evidence(rows,a,b,radar,raw,fs)
        if proof is None:
            from .state_start import recover as setup
            setup(fs,rows,a,b,stats)
            continue
        dots,info=proof
        reset=info.get('transition') in ('corner','restart')
        ball=balls(fs,raw,a,b,reset)
        if ball is None:continue
        def players(t):return np.array([point(fs[t],j)[:2] for j in range(22)])*METRES
        cams=[pitch_first(rows,t,d,model,kit) for t,d in zip(span,dots[1:-1])]
        sensors=[combine(d,c) for d,c in zip(dots[1:-1],cams)]
        def solve(seq):
            left=sweep(players(b),seq[::-1])[-1][0] if reset else players(a-1)
            return tracks(left,players(b),seq)
        pos,hits,order=solve(sensors)
        if (order<0).any() and any(cams):
            fallback=solve(dots[1:-1])
            if (fallback[2]<0).sum()<(order<0).sum():
                sensors=dots[1:-1]
                cams=[None]*len(span)
                pos,hits,order=fallback
        if (order<0).sum()>5:continue
        if info.get('transition')=='corner':
            from .state_corner_motion import shape
            shape(pos,hits,info['peaks'])
        speed=np.linalg.norm(np.diff(pos,axis=0),axis=2)
        if speed.max()>2.97 or (hits>=0).mean()<.36:continue
        if (pos<[11*METRES[0],7*METRES[1]]).any() or (pos>[212*METRES[0],120*METRES[1]]).any():continue
        info['order']=order.tolist()
        info['original_cut']=bool(fs[a]['cut'])
        info['dots']=[np.round(d,6).tolist() for d in dots]
        info['cameras']=cams
        for i,t in enumerate(span):
            xy,peak,ends=ball[t]
            supports=dict(team={},other={},ball=[t] if peak else ends)
            f=dict(live=True,cut=reset and i==0,control='unknown',camera_mode='continued',
                   ball=[*xy,1 if peak else 7],team=[],other=[],supports=supports,
                   fade=dict(span=[a,b],readings={},ball=peak))
            if i==0:f['fade']['proof']=info
            if cams[i]:f['camera_pose']=cams[i]['pose']
            for j in range(22):
                key=('team','other')[j//11]
                idx=-100-j%11
                k=hits[i,j]
                loc=(pos[i+1,j]/METRES).round(3).tolist()
                state=7
                if k>=0:
                    p=sensors[i][k]
                    f['fade']['readings'][str(j)]=[int(k),*loc,int(p[2]),int(p[3]),int(p[4])]
                    if p[2]>=0:state=4 if p[3]<=100 else 1
                f[key].append([idx,*loc,state,a])
                supports[key][str(idx)]=[t] if state!=7 else ([b] if reset else [a-1,b])
            fs[t]=f
        # A short missing run bounded by two unambiguous detections in
        # this same slot is a bridge. Longer and one-sided gaps stay weak.
        from .state_players import slot
        for j in range(23):
            anchors=[t for t in span if point(fs[t],j)[2] in (1,4)]
            for l,r in zip(anchors,anchors[1:]):
                if not 2<=r-l<=5:continue
                p,q=point(fs[l],j),point(fs[r],j)
                if distance(p,q)>(5.5 if j==22 else 1.75)*(r-l):continue
                for t in range(l+1,r):
                    if distance(point(fs[t],j),between(p[:2],q[:2],(t-l)/(r-l)))>.0015:break
                else:
                    for t in range(l+1,r):
                        if j==22:
                            fs[t]['ball'][2]=5
                            fs[t]['supports']['ball']=[l,r]
                        else:
                            player=slot(fs[t],j)
                            player[3]=5
                            fs[t]['supports'][('team','other')[j//11]][str(player[0])]=[l,r]
                        stats['fade_bridge']+=1
        for t,(xy,peak,ends) in ball.items():
            if a<=t<b:continue
            f=fs[t]
            f['fade_guide']=[a,b,f['ball'][:3]]
            f['ball'][:2]=xy
            for u in (t-1,t):
                if 'motion30' in fs[u]:fs[u]['motion30']=[p for p in fs[u]['motion30'] if p[0]!=22]
        stats['continued_play']+=len(span)


def verify(fs,original,i):
    """Replay the matching proof and validate both edges of an added interval."""
    f=fs[i]
    a,b=f['fade']['span']
    assert 6<=a<=i<b<=len(fs)-6 and b-a<=54
    assert f['live'] and not original[i]['live']
    assert f['control']=='unknown'
    if 'setup' in f['fade']:
        from .state_start import verify as check_setup
        assert f['camera_mode']=='kickoff'
        return check_setup(fs,i)
    assert f['camera_mode']=='continued'
    assert fs[a].get('fade',{}).get('span')==[a,b] and 'proof' in fs[a]['fade']
    if a!=i:
        assert not f['cut']
        return
    assert original[a-1]['live'] and original[b]['live'] and fs[b]['cut']
    proof=f['fade']['proof']
    assert proof['span']==[a,b]
    good,change,movement=proof['flow']
    dots=[np.array(d).reshape(-1,5) for d in proof['dots']]
    assert len(dots)==b-a+2 and len(proof['links'])==b-a+1
    for k,d in enumerate(dots):
        assert (10<=len(d)<=30 or k in (0,b-a+1)) and np.isfinite(d).all()
        assert np.isin(d[:,2],[-1,0,1]).all() and (d[:,3]>=215).all() and (d[:,4]>=3).all()
    for x,y,n in zip(dots,dots[1:],proof['links']):
        cost=cdist(x[:,:2],y[:,:2])
        cost[x[:,2,None]!=y[:,2]]=1e3
        assert len(pairs(cost,2.2))==n
    reset=proof.get('transition') in ('corner','restart')
    if 'original_cut' in proof:assert proof['original_cut']==bool(original[a]['cut'])
    if 'transition' in proof:
        assert original[a]['cut'] and len(proof['peaks'])==b-a
        assert transition(dots,proof['links'],proof['flow'],proof['peaks'],fs[b])==proof['transition']
    else:
        assert good>=42 and 0<=change<=11 and movement>=.15
        assert min(proof['links'])>=10 and np.mean(proof['links'])>=13
    def players(t):return np.array([point(fs[t],j)[:2] for j in range(22)])*METRES
    cams=proof['cameras']
    assert len(cams)==b-a
    for h,c in enumerate(cams):
        if not c:continue
        assert c['n']>=8 and c['error']<=1.05 and len(c['matches'])>=5
        assert fs[a+h]['camera_pose']==c['pose']
        assert all(75<=q<=100 and 2<=n<=3 for _,_,s,q,n in c['feet'])
        for j,k in c['matches']:
            assert np.linalg.norm(np.array(c['feet'][j][:2])-dots[h+1][k,:2])<=1.551
            assert dots[h+1][k,2] in (-1,c['feet'][j][2])
    sensors=[combine(d,c) for d,c in zip(dots[1:-1],cams)]
    left=sweep(players(b),sensors[::-1])[-1][0] if reset else players(a-1)
    path,hits,order=tracks(left,players(b),sensors)
    if proof.get('transition')=='corner':
        from .state_corner_motion import shape
        shape(path,hits,proof['peaks'],proof.get('kick'))
        if 'kick' in proof:
            assert any(row.get('corner_flight',{}).get('release')==a+proof['kick']-1 for row in fs[a:b])
    assert order.tolist()==proof['order'] and (order<0).sum()<=5 and (hits>=0).mean()>=.36
    supports={}
    previous=path
    if 'supplement' in proof:
        from .state_tracklets import reconstruct,evidence_ticks
        if proof.get('box_players'):
            from .state_corner_flight import tilt
            data=proof['box_players']
            assert len(data['lines'])==len(data['feet'])==b-a
            assert sum(1 for p in data['lines'] if p and p[-1]>0 and .3<tilt(p)<.46)>=6
            for p,feet in zip(data['lines'],data['feet']):
                assert not feet or p and len(p)==6
                assert all(75<=q<=100 and team in (0,1) and 2<=n<=3 for x,y,team,q,n in feet)
        assert len(proof['supplement'])==b-a
        for raw,peer in proof['supplement']:
            assert all(12<=x<=210 and 9<=y<=119 and s in (0,1) and 220<=q<=255 for x,y,s,q in raw)
            assert all(12<=x<=210 and 9<=y<=119 and s in (0,1) and 215<=q<=255 and 3<=n<=5 for x,y,s,q,n in peer)
        path,supports=reconstruct(fs,proof,path,sensors)
    takers={j for (_,j),v in supports.items() if v[3]==4}
    assert f['cut']==(reset or bool(takers))
    steps=np.linalg.norm(np.diff(path,axis=0),axis=2)
    for j in takers:
        assert original[a]['cut']
        steps[0,j]=0
    assert steps.max()<=2.97
    for h,t in enumerate(range(a,b)):
        row=fs[t]
        meta=row['fade']
        assert meta.get('local',{})=={str(j):v for (u,j),v in supports.items() if u==h}
        assert meta['span']==[a,b] and np.max(np.abs(players(t)-path[h+1]))<.001
        if not row['cut']:assert distance(fs[t-1]['ball'],row['ball'])<=7.33
        peak=meta['ball']
        if peak:
            assert peak[2]>=210 and row['ball']==[*peak[:2],1]
        elif row.get('reconstruction',{}).get('22',{}).get('method') in ('corner_flight','impact','fade_camera','set_ball'):
            assert row['ball'][2]==6
        else:
            assert row['ball'][2] in (5,7)
        for j,k in enumerate(hits[h]):
            q=point(row,j)
            rec=meta['readings'].get(str(j))
            if (h,j) in supports:
                l,r,_,_=supports[h,j]
                assert q[2]==6 and l<=h<r and (r-l>=3 or supports[h,j][3]==7)
                ticks=evidence_ticks(a,j,supports[h,j],supports) if 'original_cut' in proof else list(range(a+l,a+r))
                assert row['supports'][('team','other')[j//11]][str(-100-j%11)]==ticks
                if k>=0:
                    assert sensors[h][k,2]==-1
                    assert rec[0]==k and distance(rec[1:3],previous[h+1,j]/METRES)<.001
                else:assert rec is None
                continue
            if k<0:
                assert rec is None and q[2] in (5,7)
                continue
            d=sensors[h][k]
            if q[2]==7 and proof.get('residual_tracks'):
                assert d[2]==-1 and rec[0]==k and distance(rec[1:3],previous[h+1,j]/METRES)<.001
                assert rec[3:]==list(map(int,d[2:]))
            else:
                assert rec==[k,*q[:2],*map(int,d[2:])] and d[2] in (-1,j//11)
            assert q[2] in ((5,7) if d[2]<0 else (4,) if d[3]<=100 else (1,))
    assert distance(fs[b-1]['ball'],fs[b]['ball'])<=7.33
