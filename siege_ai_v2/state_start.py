"""Short centre-circle setup while the game overlays cover the radar."""
import numpy as np
from scipy.spatial.distance import cdist
from .state_dual import bodies
from .state_observations import pairs
from .state_hud import point
from .replay_motion import between,distance


def coherent(fs,a,b,proof):
    if not (1<=b-a<=4 and len(proof)==b-a+2):return False
    if not fs[b]['cut'] or fs[a-1].get('camera_mode')!='kickoff':return False
    if any(not fs[u]['live'] or distance(fs[u]['ball'],[111,64])>.5 for u in range(a-4,a)):return False
    if fs[b]['ball'][2] not in (1,4) or distance(fs[b]['ball'],[111,64])>1.5:return False
    if any(not fs[u].get('camera_pose') for u in (a-1,b)):return False
    if any(distance(point(fs[a-1],j),point(fs[b],j))>3.75 for j in range(22)):return False
    for side in (0,11):
        matches=sum(all(point(fs[u],j)[2] in (1,4) for u in (a-1,b)) for j in range(side,side+11))
        if matches<4:return False
    for left,right in zip(proof,proof[1:]):
        if min(len(left),len(right))<9 or len(pairs(cdist(left,right),10))<9:return False
    return True


def recover(fs,rows,a,b,stats):
    if b-a>4 or fs[a-1].get('camera_mode')!='kickoff':return
    proof=[bodies(rows,t)[:,:2].tolist() for t in range(a-1,b+1)]
    if not coherent(fs,a,b,proof):return
    for t in range(a,b):
        f=dict(live=True,cut=False,control='unknown',camera_mode='kickoff',team=[],other=[],
               supports=dict(team={},other={},ball=[a-1,b]),ball=[111,64,7],
               fade=dict(span=[a,b],setup=proof))
        for j in range(22):
            p,q=point(fs[a-1],j),point(fs[b],j)
            key=('team','other')[j//11]
            idx=-100-j%11
            xy=between(p[:2],q[:2],(t-a+1)/(b-a+1))
            status=6 if p[2] in (1,4) and q[2] in (1,4) else 7
            f[key].append([idx,*xy,status,a])
            f['supports'][key][str(idx)]=[a-1,b]
            if status==6:
                f.setdefault('reconstruction',{})[str(j)]=dict(method='setup_join',
                    anchors=[[a-1,j],[b,j]],previous=p)
        fs[t]=f
        stats['continued_play']+=1


def verify(fs,t):
    f=fs[t]
    a,b=f['fade']['span']
    if any(r.get('method')=='start_shape' for r in f.get('reconstruction',{}).values()):
        # Reproduce the original bridge before the release evidence pass.
        from .state_players import slot
        fs=list(fs)
        for u in (a-1,t,b):
            row=fs[u]=fs[u].copy()
            for side in ('team','other'):row[side]=[p.copy() for p in row[side]]
            for k,meta in row.get('reconstruction',{}).items():
                if meta['method']=='start_shape':slot(row,int(k))[1:4]=meta['previous']
        f=fs[t]
    supported=f.get('reconstruction',{}).get('22',{}).get('method')=='set_ball'
    assert not f['cut'] and f['ball']==[111,64,6 if supported else 7] and coherent(fs,a,b,f['fade']['setup'])
    for j in range(22):
        p,q=point(fs[a-1],j),point(fs[b],j)
        xy=between(p[:2],q[:2],(t-a+1)/(b-a+1))
        assert point(f,j)==[*xy,6 if p[2] in (1,4) and q[2] in (1,4) else 7]
