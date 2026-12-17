"""Audit serialized pitch replays against the original live mask and slot anchors."""
from collections import Counter
import json
from pathlib import Path
import sys
from .pitch_inputs import REFERENCE
from .continuous_replay import BRIDGE,FORECAST,REFERENCE as UNKNOWN
from .replay_motion import between,distance


def check_solution(frames,i,j,p,anchors,meta):
    """Validate the new evidence separately from ordinary linear bridges."""
    import math
    ball=j==22
    xy=p[:2] if ball else p[1:3]
    method=meta['method']
    if method=='start_shape':
        from .state_start_shape import verify as check_shape
        assert not ball
        check_shape(frames,i,j,anchors,meta)
        return
    if method=='release_depth':
        from .state_start_depth import verify as check_depth
        assert not ball
        check_depth(frames,i,j,anchors,meta)
        return
    if method=='set_ball':
        from .state_set_ball import support
        assert ball and meta['previous'][2]==7 and frames[i].get('fade')
        assert meta['anchors']==[[u,22] for u in anchors]
        assert support(frames,i)==(anchors,xy)
        return
    if method=='fade_camera':
        from .state_fade_ball import verify
        assert ball and len(anchors)==2 and anchors[0]<i<anchors[1]
        assert meta['anchors']==[[t,22] for t in anchors]
        verify(frames,*anchors)
        return
    if method=='contact_motion':
        assert ball and len(anchors)==2 and anchors[0]<i<anchors[1]
        assert frames[i]['contact_motion']==anchors[0]
        assert frames[anchors[0]]['contact_fit']['end']==anchors[1]
        return
    assert all(math.isfinite(a) for a in xy)
    assert anchors==[u for u,k in meta['anchors']] and meta['previous']
    lo,hi=min(i,*anchors),max(i,*anchors)
    assert all(frames[u]['live'] for u in range(lo,hi+1))
    for u,k in meta['anchors']:
        if ball:
            assert k==22
            if method not in ('dense','centre','carry','paired_ball'):assert frames[u]['ball'][2] in (1,3,4)
        else:
            assert 0<=k<22 and k//11==j//11
            q=frames[u][('team','other')[k//11]][k%11]
            assert q[3] in (1,3,4)
            if method!='arrow':assert distance(xy,q[1:3])<=2.3*abs(i-u)+.61
    if method=='net':
        from .state_net import verify as check_net
        assert ball and len(anchors)==2 and lo<i<hi
        check_net(frames,lo,hi)
        return
    elif method=='impact':
        from .state_impact import solve
        a=meta['start']
        data=frames[a]['impact']
        launch=data['launch']
        assert ball and anchors==[frames[a]['flight3d']['anchors'][0],launch['anchors'][0][0]]
        assert frames[a]['flight3d']['corner'] and frames[a+2]['cut']
        assert launch['start']==a+2 and a<i<=launch['landing']<hi
        assert len(launch['ticks'])>=4 and meta['previous'][2]==(7 if i==a+1 else 6)
        assert not any(row.get('stop') for row in frames[a:hi+1])
        assert not any(row['cut'] for row in frames[a+3:hi+1])
        assert [p[:2] for p in data['proof']['peaks'][8:]]==[list(p) for p in launch['rise'][:8]]
        path,model=solve(frames,a,data['proof'],launch)
        k=5*(i-a)
        assert model==data['model'] and xy==path[k][:2]
        assert frames[i]['flight3d']['z']==path[k][2]
        assert frames[i-1]['flight3d']['samples']==path[k-4:k]
        return
    if method=='corner_flight':
        from .state_corner_flight import delivery
        assert ball and len(anchors)==1 and frames[lo]['ball'][2]==1
        proof=frames[lo]['corner_flight']
        assert lo==proof['last']<i and meta['previous'][2] in (6,7)
        assert all(not frames[u]['cut'] or u==proof['end'] for u in range(lo+1,i+1))
        release,path,z,gravity,e,r=delivery(proof['hits'],proof['readings'])
        assert release==proof['release'] and i<release+len(path)
        assert abs(e-proof['ray_error'])<.0001 and abs(r-proof['radar_error'])<.0001
        if i<release:assert xy==frames[lo]['ball'][:2]
        else:
            assert xy==path[i-release]
            assert abs(frames[i]['flight3d']['z']-z[i-release])<.006
        return
    if method=='setup_join':
        assert not ball and 'setup' in frames[i]['fade']
        assert [lo+1,hi]==frames[i]['fade']['span'] and meta['anchors']==[[lo,j],[hi,j]]
        return
    if method not in ('bridge','keeper','hud_path','foot_path','peer_path','runoff'):
        boundaries=[t for t in range(lo+1,hi+1) if frames[t]['cut']]
        if boundaries:
            raise AssertionError(f"{method} at tick {i}, slot {j} uses anchors {anchors} across cuts {boundaries}")
    if method=='departure':
        from .state_departure import estimate
        from .state_geometry import METRES,ORIGIN
        assert ball and len(anchors)==4 and meta['previous'][2] in (6,7)
        contact,*future=anchors
        rays=meta['rays']
        start=rays[0][0]
        assert future==list(range(hi-2,hi+1)) and all(frames[u]['ball'][2]==1 for u in future)
        assert len(rays)>=5 and [p[0] for p in rays]==list(range(start,future[0]))
        assert all(p[-1]>=.88 for p in rays) and contact<i<future[0]
        assert all(not f.get('stop') for f in frames[contact:hi+1])
        _,release,path,z,g=estimate(frames,rays,contact,future)
        assert release==meta['release'] and release<i
        if i>=start:
            assert abs(frames[i]['flight3d']['z']-max(0,z[i-start]))<.006
            assert distance(xy,path[i-start]/METRES+ORIGIN)<.002
        else:
            assert distance(xy,between(frames[release]['ball'][:2],frames[start]['ball'][:2],
                                       (i-release)/(start-release)))<.002
    elif method=='flight_fit':
        import numpy as np
        from .state_arc import fit
        from .state_geometry import METRES,ORIGIN
        assert ball and len(anchors)>=3 and sorted(set(anchors))==anchors
        assert all(frames[u]['ball'][2]==1 for u in anchors)
        rays=np.array(meta['rays'])
        ticks=rays[:,0].astype(int)
        assert 6<=len(ticks)<=20 and (np.diff(ticks)==1).all() and i in ticks
        assert min(ticks)>=0 and max(ticks)<len(frames) and rays[:,6].min()>=.78
        assert all(frames[u]['live'] and not frames[u].get('stop') and
                   (u==ticks[0] or not frames[u]['cut']) for u in ticks)
        coords=np.array([frames[u]['ball'][:2] for u in anchors])
        feet=np.full((len(ticks),2),np.nan)
        feet[np.asarray(anchors)-ticks[0]]=(coords-ORIGIN)*METRES
        path,h,g,e,r=fit(ticks,rays[:,1:3],rays[:,3:6],feet)
        j0=i-ticks[0]
        assert abs(frames[i]['flight3d']['z']-max(0,h[j0]))<.006
        expected=path[j0]/METRES+ORIGIN
        if anchors[0]<i<anchors[-1]:expected=[np.interp(i,anchors,c) for c in coords.T]
        if meta.get('edge'):
            assert j0 in (0,1,len(ticks)-2,len(ticks)-1) and distance(xy,expected)<=2.202
        else:assert distance(xy,expected)<.002
    elif method=='paired_ball':
        import numpy as np
        from .state_geometry import METRES,ORIGIN
        assert ball and len(anchors)>=4 and anchors==sorted(set(anchors))
        assert max(np.diff(anchors))<=6 and anchors[0]-1<=i<=anchors[-1]
        assert meta['contacts']>=max(3,len(anchors)*.45)
        evidence=meta['evidence']
        assert [p[0] for p in evidence]==anchors and frames[i].get('paired_ground')
        for t,x,y,q,h in evidence:
            assert len(set(r[0] for r in h))>=2 and q>=.55
            assert all(v//5==t and math.hypot(a-c,b-d)<=1.752 and s>=.46 for v,a,b,c,d,s in h)
            coords=np.asarray(h)[:,1:5]
            assert np.linalg.norm(np.median(.6*coords[:,:2]+.4*coords[:,2:],axis=0)-[x,y])<.002
        if i<anchors[0]:
            assert len(meta['extra'])>=2 and all(v//5==i and q>=.85 for v,x,y,q in meta['extra'])
            p0=np.median(np.asarray(meta['extra'])[:,1:3],axis=0)
        else:
            p0=np.array([np.interp(i,anchors,[v[k] for v in evidence]) for k in (1,2)])
        assert distance(xy,p0/METRES+ORIGIN)<.002
    elif method=='goal_line':
        from .state_goal import crossing
        from .state_geometry import METRES
        assert ball and len(anchors)==3 and frames[i]['goal_region']
        tick,score,start,side,previous=frames[i]['goal_context']
        assert tick==meta['score_tick'] and score and previous==meta['previous']
        t,s,y,ids=crossing(frames,tick)
        assert (start,side,anchors)==(t,s,ids) and t<i<=t+15
        assert len(set(meta['locks']))>=3 and max(meta['locks'])-min(meta['locks'])<=5
        line=208 if s==1 else 14
        for v in meta['locks']:
            q=frames[v]['goal_context'][4]
            assert q[2]==4 and distance(q,[line-s*11/METRES[0],64])<1.35
        assert distance(xy,[line+s,y/METRES[1]+11])<.001
    elif method=='runoff':
        import numpy as np
        from .state_geometry import METRES,ORIGIN
        start,end,side=meta['start'],meta['end'],meta['side']
        assert ball and len(anchors)==1 and anchors[0]<=start<i<end<len(frames)
        assert frames[start+1]['cut'] and frames[end]['cut'] and meta['lock']>=16
        assert meta['previous'][2] in (4,7) and side in (-1,1)
        peaks=meta['peaks']
        assert len(peaks)>=15 and sum(v[3]>=.6 for v in peaks)>=10
        assert side*(peaks[-1][1]-peaks[0][1])>=48
        assert all(1<=b[0]-a[0]<=6 for a,b in zip(peaks,peaks[1:]))
        assert all(1<(v[4]-(105 if side==1 else 0))*side<10 for v in peaks)
        origin=(np.array(frames[start]['ball'][:2])-ORIGIN)*METRES
        knots=np.array([[5*start+2,*origin]]+[[v[0],*v[4:]] for v in peaks])
        world=np.array([np.interp(5*i+2,knots[:,0],col) for col in knots[:,1:].T])
        assert np.linalg.norm(world-meta['footprint'])<.001
        target=world/METRES+ORIGIN
        target[0]=np.clip(target[0],11.5,210.5)
        assert distance(xy,target)<.001
    elif method in ('hud_path','foot_path','peer_path'):
        pitch=method!='hud_path'
        if method=='peer_path':
            assert not ball and len(meta['alignment'])==hi-lo+1
            assert all(n>=5 and n>=.78*total for n,total in meta['alignment'])
        if method=='foot_path':
            left,right,error,lines,support=meta['registration']
            assert not ball and left<=lo<hi<=right and right-left<=12
            assert error<=1.65 and lines>=3 and support>=75
            assert frames[left]['camera_pose'] and frames[right]['camera_pose']
        assert len(anchors)==1 and 1<=hi-lo<=14
        u,k=meta['anchors'][0]
        route=meta['route']
        assert len(route)==hi-lo and route[-1][0]==u
        x,y,n,q=meta['reading']
        assert xy==[x,y] and meta['previous'][2]==7
        if n==0:
            left,right=meta['bracket']
            assert ball and distance(left,right)<=.701 and distance(xy,between(left,right,.5))<.002
        else:
            assert (2 if pitch else 3)<=n<=5 and q>=(75 if pitch else 185 if ball else 215)
        if ball:assert not any(f.get('stop') for f in frames[lo:hi+1])
        last=xy
        for t,(r,x,y,count,a,b) in enumerate(route,1):
            assert r==i+t*(1 if u>i else -1)
            if meta.get('unclassified'):
                assert not pitch and a>=13 and b==0
            else:
                assert min(a,b)>=(2 if pitch else 3) and a+b>=(6 if pitch else 10)
            assert distance(last,[x,y])<2.252
            if count==0:
                assert ball and t<len(route) and distance(last,route[t][1:3])<=.701
                assert distance([x,y],between(last,route[t][1:3],.5))<.002
            else:assert (2 if pitch else 3)<=count<=5
            last=[x,y]
        anchor=frames[u]['ball'] if ball else frames[u][('team','other')[k//11]][k%11][1:3]
        assert distance(last,anchor)<1.452
    elif method=='centre':
        from .state_restarts import centre
        assert ball and xy==[111,64] and len(anchors)>=3 and all(centre(frames[u]) for u in anchors)
    elif method=='stationary':
        assert not ball and len(anchors)>=4 and anchors[-1]-anchors[0]<=8
        assert i<anchors[0] and i>=min(meta['ticks'])-5 and i<=max(meta['ticks'])+5
        assert all(distance(xy,frames[u][('team','other')[j//11]][j%11][1:3])<1.86 for u in anchors)
    elif method in ('corner','arrow','throw','boundary'):
        ticks=meta['ticks']
        assert len(set(ticks))>=6 and all(0<=u<len(frames) and frames[u]['live'] for u in ticks)
        assert not any(f['cut'] for f in frames[min(i,*ticks)+1:max(i,*ticks)+1])
        if method=='arrow':
            assert not ball and len(meta['screen'])>=5 and len(anchors)>=4
            assert all(min(abs(v-16),abs(v-944))<12 for v in meta['screen'])
            assert distance(xy,frames[i]['ball'])<2.5
        elif method=='throw':
            assert ball and len(meta['posts'])>=2 and len(ticks)>=10
            assert meta['release']<anchors[0] and i<anchors[0]
            hold=[meta['hold'][0]*194/105+14,meta['hold'][1]*106/68+11]
            u=max(0,(i-meta['release'])/(anchors[0]-meta['release']))
            assert distance(xy,between(hold,frames[anchors[0]]['ball'][:2],u))<.003
        elif method=='corner':
            assert ball and len(ticks)>=12 and xy==frames[anchors[0]]['ball'][:2]
        else:
            assert ball and len(anchors)==2 and min(abs(xy[1]-11),abs(xy[1]-117))<.01
            assert distance(xy,frames[anchors[0]]['ball'])<5
    elif method=='keeper':
        assert ball and len(anchors)==2 and lo<i<hi and hi-lo<=54
        route={hi:frames[hi]['ball'][:2]}
        for u,key,k,x,y in meta['evidence']:
            q=frames[u][key][k]
            assert lo<=u<=meta['release'] and q[3] in (1,3,4)
            assert min(distance(q[1:3],(v,64)) for v in (14,208))<=12
            route[u]=q[1:3]
        assert lo in route and meta['release'] in route and hi-meta['release']<=8
        a=max(t for t in route if t<=i);b=min(t for t in route if t>i)
        assert distance(xy,between(route[a],route[b],(i-a)/(b-a)))<.003
    elif method=='launch':
        assert ball and len(anchors)==1 and len(meta['ticks'])>=4
        assert not any(f['cut'] for f in frames[meta['start']+1:hi+1])
        assert meta['start']<=i<hi and hi-meta['landing']<=5
        assert len(meta['rise'])>=8 and all(p[1]>q[1] for p,q in zip(meta['rise'],meta['rise'][1:]))
        assert .3<=meta['launch'][2]<=13 and 3<=meta['launch'][3]<=35
        if i<=meta['landing']:assert 0<=frames[i]['flight3d']['z']<=22
    elif method=='carry':
        slot=meta['slot']
        assert ball and 0<=slot<22 and len(anchors)>=4 and min(anchors)<=i<=max(anchors)
        assert [p[0] for p in meta['evidence']]==anchors
        assert sum(p[3]>=.82 for p in meta['evidence'])>=2
        for u,x,y,score,n in meta['evidence']:
            q=frames[u][('team','other')[slot//11]][slot%11]
            assert n>=2 and q[3] in (1,3,4)
            assert math.hypot((q[1]-14)*105/194-x,(q[2]-11)*68/106-y)<2.5
    elif method=='challenge':
        assert ball and len(anchors)==2 and anchors[0]<i<anchors[1] and hi-lo<=4
        assert any(f.get('stop') for f in frames[lo:hi+1])
        assert meta['mode'] in ('image','body')
        xy0,xy1=frames[lo]['ball'][:2],frames[hi]['ball'][:2]
        assert distance(xy,between(xy0,xy1,(i-lo)/(hi-lo)))<1.33
    elif method in ('dense','beam'):
        assert ball and meta['count']>=3 and meta['score']>=.55 and i in meta['ticks']
        if method=='dense':assert anchors==[i] and len(meta['ticks'])>=4
        else:assert distance(xy,frames[anchors[0]]['ball'])<=7.401*abs(anchors[0]-i)
    elif method=='linked':
        assert not ball and len(meta['hits'])>=3
        assert any(t==i and s in (1,3,4) and math.hypot((xy[0]-14)*105/194-x,(xy[1]-11)*68/106-y)<1.405
                   for t,x,y,s in meta['hits'])
    elif method=='bridge':
        assert not ball and len(anchors)==2 and anchors[0]<i<anchors[1] and meta['radius']<=2.4
    else:
        assert method=='interaction' and not ball and meta['radius']<=1.65


def audit(frames,original):
    if len(frames)!=len(original):
        raise ValueError("Timeline length changed")
    # Replay the goalkeeper corrections from saved HUD scans. Audit original
    # dependencies against their original slots and measure the rendered path.
    display=frames
    from .state_reset_links import audit as check_links
    reset_stats=check_links(display)
    from .recovery_estimate import restore_and_check as check_context
    frames=check_context(frames)
    from .recovery_finishes import restore_and_check as check_finishes
    frames=check_finishes(frames)
    from .recovery_restart import restore_and_check as check_restarts
    frames=check_restarts(frames)
    from .recovery_challenge import restore_and_check as check_challenges
    frames=check_challenges(frames)
    from .recovery_team import restore_and_check as check_team
    frames=check_team(frames)
    from .recovery_clearance import restore_and_check as check_lift
    from .recovery_rebound import restore_and_check as check_rebounds
    from .recovery_penalty import restore_and_check as check_penalties
    frames=check_penalties(check_rebounds(check_lift(frames)))
    from .recovery_air import restore_and_check as check_air
    frames=check_air(frames)
    from .recovery_routes import restore_and_check as check_routes
    frames=check_routes(frames)
    from .state_spacing import restore_and_check as check_spacing
    frames=check_spacing(frames)
    from .state_throw_in import restore_and_check as check_throws
    frames=check_throws(frames)
    from .recovery_pair import restore_and_check as check_pairs
    frames=check_pairs(frames)
    from .state_player_fusion import restore_and_check as check_markers
    frames=check_markers(frames)
    if any('touch_prior' in f or 'touch_fit' in f or f.get('flight3d',{}).get('aerial_touch') for f in frames):
        from .state_aerial_touch import restore_and_check as check_touch
        frames=check_touch(frames)
    if any('runup_prior' in f or 'runup_fit' in f for f in frames):
        from .state_runup import restore_and_check as check_runup
        frames=check_runup(frames)
    if any('deflection_prior' in f or 'deflection_fit' in f for f in frames):
        from .state_deflection import restore_and_check as check_deflections
        frames=check_deflections(frames)
    if any('stationary_prior' in f or 'stationary_proof' in f for f in frames):
        from .state_stationary import restore_and_check as check_stationary
        frames=check_stationary(frames)
    if any('reveal_prior' in f or 'reveal' in f for f in frames):
        from .state_reveal import restore_and_check as check_reveal
        frames=check_reveal(frames)
    if any('run_prior' in f or 'open_runs' in f for f in frames):
        from .state_open_runs import restore_and_check as check_runs
        frames=check_runs(frames)
    if any('pan_prior' in f or 'pan_fit' in f or f.get('flight3d',{}).get('pan') for f in frames):
        from .state_pan_flight import restore_and_check as check_pan
        frames=check_pan(frames)
    if any('occupancy_prior' in f or 'occupancy' in f or 'occupancy_nodes' in f for f in frames):
        from .state_occupancy import restore_and_check as check_occupancy
        frames=check_occupancy(frames)
    if any('keeper_prior' in f or 'keeper_repair' in f or 'keeper_evidence' in f for f in frames):
        from .state_keeper_slots import restore_and_check
        frames=restore_and_check(frames)
    stats=Counter({'reset_'+k:v for k,v in reset_stats.items()})
    for i,(f,old) in enumerate(zip(frames,original)):
        if 'fade' in f:
            from .state_fades import verify
            verify(frames,original,i)
            stats['continued_play']+=1
        elif f["live"]!=old["live"]:
            raise ValueError("Changed live mask")
        if old["cut"] and not f["cut"] and 'fade' not in f:
            a,b,spread,*hud=f["camera_continuity"]
            assert i and original[i-1]["live"] and f["live"]
            if not original[i-1]["cut"]:
                assert min(a,b)>=3 and a+b>=8 and spread<=6 and len(hud)==2 and min(hud)>=7 and sum(hud)>=16
                assert i+1==len(original) or not original[i+1]["cut"]
            assert (min(a,b)>=2 and a+b>=7 and spread<=8 or
                    a+b>=3 and spread<=5 and len(hud)==2 and min(hud)>=6 and sum(hud)>=16)
            stats["confirmed_continuity"]+=1
        if not f["live"]:
            assert not (f["team"] or f["other"] or f["ball"])
            continue
        stats["live"]+=1
        if 'contact_fit' in f:
            from .state_contact_motion import verify as check_contact
            check_contact(frames,i)
        if 'contact_motion' in f:
            start=f['contact_motion']
            assert 0<=start<=i<frames[start]['contact_fit']['end']
        flag=None
        if 'view_from' in f:
            from .state_view_bridge import verify as check_view
            check_view(frames,i)
        if 'flag_setup' in f:
            from .state_flag_setup import verify as check_flag
            flag=check_flag(frames,i)
        states=[]
        for key in ("team","other","ball"):
            is_ball=key=="ball"
            row=[f[key]] if is_ball else f[key]
            if not is_ball:
                assert len(row)==len(set(p[0] for p in row))==11
            for k,p in enumerate(row):
                assert p
                a=0 if is_ball else 1
                state=p[a+2]
                rendered=display[i][key] if is_ball else display[i][key][k]
                states.append(rendered[a+2])
                if states[-1]==UNKNOWN:stats["reference_points"]+=1
                assert 1<=state<=7
                if i and frames[i-1]["live"] and not f["cut"]:
                    prev=display[i-1][key] if is_ball else display[i-1][key][k]
                    if UNKNOWN not in (states[-1],prev[a+2]):
                        drift=distance(rendered[a:a+2],prev[a:a+2])
                        stats[key+"_steps"]+=1
                        stats[key+"_jumps"]+=drift>(7.401 if is_ball else 3.)
                marker=22 if is_ball else k+(11 if key=='other' else 0)
                curve=f.get('two_sided',{}).get(str(marker))
                if curve:
                    import numpy as np
                    from .state_smoother import interpolate,METRES
                    left,right,w,*old=curve
                    assert state in (2,5) and 0<w<=1 and 2<=left<i<right<len(frames)-2
                    assert all(frames[u]['live'] and (u==left-2 or not frames[u]['cut'])
                               and not (is_ball and frames[u].get('stop')) for u in range(left-2,right+3))
                    bounds=[frames[u][key] if is_ball else frames[u][key][k]
                            for u in (left-2,left,right,right+2)]
                    assert all(q[a+2] in (1,3,4) for q in bounds)
                    v,l,r,z=[np.array(q[a:a+2])*METRES for q in bounds]
                    line,bend=interpolate(l,r,(l-v)/2,(z-r)/2,right-left)
                    assert np.linalg.norm(line[i-left-1]-np.array(old)*METRES)<.021
                    assert np.linalg.norm((line+w*bend)[i-left-1]-np.array(p[a:a+2])*METRES)<.002
                if state<BRIDGE:
                    continue
                anchors=f["supports"][key]
                if not is_ball:
                    assert p[0]==-100-k
                    anchors=anchors[str(p[0])]
                assert anchors and all(0<=j<len(frames) and frames[j]["live"] for j in anchors)
                if state==UNKNOWN:
                    prior=display[i].get('occupancy_prior')
                    mapping=display[i]['occupancy_nodes'] if prior and prior[0]==key else None
                    if (k in mapping and display[i][key][mapping.index(k)][3]==UNKNOWN if mapping is not None
                            else states[-1]==UNKNOWN):
                        stats["max_age_ticks"]=max(stats["max_age_ticks"],abs(i-anchors[0]))
                    continue
                j=22 if is_ball else k+(11 if key=='other' else 0)
                if flag is not None and j in (22,flag):
                    assert state==FORECAST and anchors==frames[f['flag_setup'][1]]['kick_view'][1:3]
                    continue
                if str(j) in f.get('fade',{}).get('local',{}):
                    # The complete path and each detector match were replayed
                    # at the first frame of the restored interval.
                    assert not is_ball and state==FORECAST and 'setup' not in f['fade']
                    continue
                meta=f.get('reconstruction',{}).get(str(j))
                if meta:
                    assert state==FORECAST
                    check_solution(frames,i,j,p,anchors,meta)
                    continue
                if state==FORECAST and 'kick_view' in f and (is_ball or f.get('kick_body')==[key,k]):
                    goal,first,last,count=f['kick_view']
                    assert anchors==[first,last] and first-2<=i<=last+2 and count>=8
                    assert all(frames[u]['live'] and frames[u].get('kick_view')==f['kick_view']
                               for u in range(min(first,i),max(last,i)+1))
                    assert p[a:a+2]==[goal-1 if goal==208 else goal+1,116 if is_ball else 119]
                    continue
                lo,hi=min(i,*anchors),max(i,*anchors)
                assert all(frames[j]["live"] and (j==lo or not frames[j]["cut"])
                           and not (is_ball and frames[j].get("stop")) for j in range(lo,hi+1))
                ends=[frames[j][key] if is_ball else frames[j][key][k] for j in anchors]
                assert all(q[a+2]<BRIDGE for q in ends)
                if state==BRIDGE:
                    l,r=anchors
                    assert l<i<r
                    xy=between(*(q[a:a+2] for q in ends),(i-l)/(r-l))
                    if curve:
                        assert [l,r]==curve[:2]
                    elif not is_ball and k in f.get('curve',{}).get(key,[]):
                        assert distance(p[a:a+2],xy)<=1.602 and r-l<=54
                    else:
                        assert distance(p[a:a+2],xy)<.002
                elif state==FORECAST:
                    if not is_ball and f.get('corner_setup',{}).get(key,[None])[0]==k:
                        _,start,end=f['corner_setup'][key]
                        assert frames[start]['restart'][0]=='corner' and start<=i<anchors[0]
                        assert len(anchors)>=4 and end<=anchors[0] and anchors[-1]<end+6
                        assert all(q[3] in (1,3,4) and distance(q[1:3],frames[start]['ball'])<2.5 for q in ends)
                        continue
                    if is_ball and 'keeper_release' in f:
                        key0,slot,release,_=f['keeper_release']
                        l,r=anchors
                        assert l<i<r and l+5<release<r and r-l<=60
                        pos=frames[min(i,release)][key0][slot]
                        assert pos[3] in (4,5) and frames[min(i,release)]['keeper_cue'][:2]==[key0,slot]
                        expected=pos[1:3] if i<=release else between(pos[1:3],ends[-1][:2],(i-release)/(r-release))
                        assert distance(expected,p)<.002
                        continue
                    if is_ball and 'clearance' in f:
                        t,launch,peaks=f['clearance']
                        l,r=anchors
                        assert l<i<r and 22<=r-l<=42 and l<t<=l+12
                        assert len(peaks)==4 and all(b[1]<a[1]-13 for a,b in zip(peaks,peaks[1:]))
                        assert any(q[3] in (1,3,4) and q[1:3]==launch for key0 in ('team','other')
                                   for q in frames[t][key0])
                        continue
                    if not is_ball and str(k) in f.get("setup_player",{}).get(key,{}):
                        start,end,keeper=f["setup_player"][key][str(k)]
                        assert start<=i<anchors[0]<=start+48 and len(anchors)==4
                        assert anchors[-1]-anchors[0]<=5 and anchors[0]-end<=(15 if keeper else 4)
                        assert all(frames[u]['restart'][0]=='kickoff' for u in range(start,end))
                        assert all(q[3] in (1,3,4) and distance(q[1:3],p[1:3])<=2.4 for q in ends)
                        if keeper:assert min(distance(p[1:3],(x,64)) for x in (14,208))<6
                        continue
                    if not is_ball and k in f.get("goal_line",{}).get(key,[]):
                        assert len(anchors)==4 and abs(i-anchors[0])<=30
                        assert all(q[3] in (1,3,4) and distance(q[1:3],ends[0][1:3])<=1.8 for q in ends)
                        assert min(distance(ends[0][1:3],(x,64)) for x in (14,208))<=5
                        continue
                    if is_ball and "restart" in f:
                        kind,ticks=f["restart"]
                        assert kind in ("kickoff","corner") and 0<anchors[0]-i<=48 and len(ticks)>=6
                        assert all(frames[u]["live"] and u<anchors[0] for u in ticks)
                        continue
                    if is_ball and ("touchline" in f or "goal_area" in f):
                        side,slot,ticks=f.get("touchline") or f["goal_area"]
                        assert len(ticks)>=5 and anchors[0]<i<anchors[1] and anchors[1]-anchors[0]<=60
                        assert all(anchors[0]<=u<=anchors[1] and frames[u][side][slot][3] in (1,3,4)
                                   for u in ticks)
                        continue
                    assert abs(i-anchors[0])<=((6 if len(anchors)==4 else 3) if is_ball else 18)
                    if len(anchors)==4:
                        assert all(q[a+2] in (1,3,4) for q in ends)
        stats["source_only"]+=all(s in (1,3,4) for s in states)
        stats["all_players_supported"]+=UNKNOWN not in states[:22]
        stats["ball_supported"]+=states[-1]!=UNKNOWN
        stats["all_supported"]+=UNKNOWN not in states
        stats["all_displayed"]+=len(states)==23
    return stats


if __name__=="__main__":
    folder=Path(sys.argv[1])
    results={}
    for name in ("siege","noir"):
        def frames(root):
            return json.loads((root/name/"timeline.json").read_bytes())["frames"]
        results[name]=audit(frames(folder),frames(REFERENCE))
        print(name,results[name])
    (folder/"continuity-audit.json").write_text(json.dumps(results,indent=2))
