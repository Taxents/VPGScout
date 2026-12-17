"""Recover players as the radar appears behind a stationary restart overlay."""
import numpy as np
from .state_geometry import METRES
from .state_hud import point,read
from .state_motion import measure
from .state_open_runs import solve as assign
from .replay_motion import distance


def windows(fs):
    for t,f in enumerate(fs):
        if not (f['cut'] and f['live'] and t+16<len(fs)):continue
        if any(point(f,j)[2]!=7 for j in range(22)):continue
        a=t+1
        if not fs[a]['live'] or fs[a]['cut'] or fs[a]['ball'][2]==7:continue
        for b in range(a+1,a+16):
            row=fs[b]
            if not row['live'] or row['ball'][2]==7 or distance(row['ball'],fs[a]['ball'])>1.3:break
            if row['cut'] and b-a>=7 and all(point(row,j)[2]!=7 for j in range(22)):
                if any(r.get('fade') or r.get('run_prior') or r.get('occupancy_prior') for r in fs[t:b]):break
                if sum(point(fs[a],j)[2]==7 for j in range(22))>=8:yield a,b
                break


def collect(rows,radar,alternate,shift,a,b):
    main=[]
    peer=[]
    for i in range(a,b):
        d=read(rows,i,radar)
        main.append(d[d[:,2]!=2].round(6).tolist())
        q=read(alternate,i,[1,0])
        q=q[q[:,2]!=2]
        q[:,:2]=q[:,:2]/METRES+shift
        peer.append(q.round(5).tolist())
    flow=[r[0] for r in rows[5*a+3:5*b+3]]
    return dict(main=main,peer=peer,flow=flow)


def solve(fs,a,b,data):
    flow=np.asarray(data['flow'])
    if flow.shape!=(5*(b-a),4) or not np.isfinite(flow).all():return []
    if flow[:,2].min()<90 or flow[:,3].max()>3 or abs(flow[:,:2]).max()>.4:return []
    main,peer=data['main'],data['peer']
    if len(main)!=b-a or len(peer)!=b-a or min(map(len,main))<15:return []
    for scans,scale in ((main,METRES),(peer,np.ones(2))):
        for scan in scans:
            for x,y,s,q,h in scan:
                if not (2<=x/scale[0]<=220 and -1<=y/scale[1]<=129 and s in (0,1)
                        and 215<=q<=255 and 3<=h<=5):return []
    # Only the assignment problem spans these resets. Playback retains all
    # original cuts. Validate each selected slot against its own future.
    work=list(fs)
    for i in range(a,b):work[i]=dict(fs[i],cut=i==a)
    info=dict(span=[a,b],dots=[[],*main,[]],supplement=[[[],q] for q in peer],cameras=[None]*(b-a))
    accepted=[]
    for j,l,r,path,hits in assign(work,info):
        if l or r>b-a-2:continue
        end=[point(f,j) for f in fs[a+r:b+1]]
        if sum(p[2] in (1,3,4) for p in end)<2:continue
        if any(distance(p,q)>2.3 for p,q in zip(end,end[1:])):continue
        if any(any(k==j for k,_ in f.get('motion30',[])) for f in fs[a-1:a+r]):continue
        accepted.append([j,r,path,hits])
    return accepted


def apply(fs,a,b,data,runs):
    trial=[]
    for t in range(a-1,b):
        f=fs[t]
        row=dict(f,reveal_prior={k:f[k] for k in ('team','other','supports')},
                 team=f['team'].copy(),other=f['other'].copy(),
                 supports={k:v.copy() for k,v in f['supports'].items()})
        for j,r,path,hits in runs:
            if t>=a+r:continue
            key=('team','other')[j//11]
            p=f[key][j%11]
            if p[3]!=7:raise ValueError('Cannot move an occupied slot')
            # The first dark frame has no primary evidence. Retain its weak
            # label while aligning the guide to the first visible position.
            row[key][j%11]=[p[0],*path[max(0,t-a)],7 if t<a else 6,p[4]]
            if t>=a:row['supports'][key][str(p[0])]=[a+h for h in hits]
        trial.append(row)
    trial[0]['reveal']=[b,data,runs]
    if any(f.get('flight3d') for f in trial):return False
    before=measure(fs[a-1:b])
    after=measure(trial)
    if after['player_jumps'] or after['overlap']>before['overlap']:return False
    fs[a-1:b]=trial
    return True


def recover(fs,rows,radar,alternate,shift,stats):
    if alternate is None or radar is None:return
    for a,b in list(windows(fs)):
        data=collect(rows,radar,alternate,shift,a,b)
        runs=solve(fs,a,b,data)
        if runs and apply(fs,a,b,data,runs):
            stats['reveal_estimates']+=sum(r for _,r,_,_ in runs)
            stats['reveal_hits']+=sum(len(h) for *_,h in runs)


def original(f):
    if 'reveal_prior' not in f:return f
    row=f.copy()
    row.update(row.pop('reveal_prior'))
    row.pop('reveal',None)
    return row


def restore_and_check(frames):
    base=[original(f) for f in frames]
    assert all('reveal' not in f for f in base)
    valid=set(windows(base))
    replay=base.copy()
    for i,f in enumerate(frames):
        if 'reveal' not in f:continue
        b,data,runs=f['reveal']
        assert (i+1,b) in valid and runs and solve(base,i+1,b,data)==runs
        assert apply(replay,i+1,b,data,runs)
    assert replay==frames
    return base
