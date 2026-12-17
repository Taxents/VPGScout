"""Separate a duplicated outfield track from a missing goalkeeper at kickoff.

A single radar dot is insufficient. Require a sustained isolated trajectory,
independent post-gap observations, a physically implausible join to goal and
an outfield pair which repeatedly occupies the same location.
"""
from itertools import groupby
import numpy as np
from .state_geometry import METRES
from .state_hud import read, point
from .state_players import slot
from .replay_motion import distance, between


def candidates(fs,a,b):
    if not fs[a]['cut'] or not 6<=b-a<=48 or b+66>=len(fs):return
    if any(f.get('fade') or f['ball'][2]==7 or distance(f['ball'],[111,64])>.55 for f in fs[a:b]):return
    for team in (0,1):
        ids=range(team*11,team*11+11)
        xs=[point(fs[a],j)[0] for j in ids]
        side=1 if np.median(xs)>111 else -1
        if max((x-111)*side for x in xs)>71:continue
        for j in ids:
            for t in range(b+1,b+60):
                if not fs[t]['live'] or fs[t]['cut']:break
                p=point(fs[t],j)
                if (p[0]-111)*side<81 or abs(p[1]-64)>10 or p[2] not in (1,3):continue
                l=t-1
                while l>b and point(fs[l],j)[2]==5:l-=1
                if t-l<12 or l-b<12 or distance(point(fs[l],j),p)<30:break
                if distance(point(fs[l],j),p)/(t-l)<1.9:break
                if not all(f['live'] and not f['cut'] and not f.get('fade') for f in fs[a+1:t+5]):break
                if sum(point(fs[i],j)[2] in (1,3) and distance(p,point(fs[i],j))<4 for i in range(t,t+5))<3:break
                # Require the weaker member of a repeated duplicate pair.
                duplicate=[]
                for k in ids:
                    if point(fs[a],k)[2]!=7:continue
                    for mate in ids:
                        if k==mate or point(fs[a],mate)[2] not in (1,3,4):continue
                        d=[distance(point(fs[i],k),point(fs[i],mate)) for i in range(a,l+1)]
                        if sum(v<2 for v in d)>=max(12,.4*len(d)) and min(d)<1:
                            duplicate.append(k)
                if len(duplicate)!=1:break
                k=duplicate[0]
                end=l+1
                if k!=j:
                    while end<t and point(fs[end],k)[2]==5:end+=1
                    if not 2<=end-l<=10 or point(fs[end],k)[2] not in (1,3,4):break
                    if distance(point(fs[l],j),point(fs[end],k))>1.8*(end-l):break
                yield j,k,l,t,end,side
                break


def trace(scans,side,team,finish):
    hits={}
    for i,scan in enumerate(scans):
        choices=[p for p in scan if p[2]==team and (p[0]-111)*side>80
                 and abs(p[1]-64)<=12 and p[3]>=215 and p[4]>=3]
        if len(choices)==1:hits[i]=choices[0][:2]
    n=len(scans)
    if all(i in hits for i in range(4)) and distance(hits[0],hits[1])>3 and all(
            distance(hits[i],hits[i+1])<1.6 for i in (1,2)):
        del hits[0]
    if len(hits)<.72*n or min(hits)>1 or max(hits)<n-3:return
    hits[n]=finish[:2]
    ticks=list(hits)
    if max(np.diff(ticks))>5:return
    if any(distance(hits[u],hits[v])>2*(v-u) for u,v in zip(ticks,ticks[1:])):return
    xy=np.array(list(hits.values()))
    if np.ptp(xy[:,0])>23 or np.ptp(xy[:,1])>15:return
    # Subpixel smoothing within the radar quantisation envelope.
    line=np.column_stack([np.interp(np.arange(n+1),ticks,x) for x in xy.T])
    path=line.copy()
    path[1:-1]=.25*line[:-2]+.5*line[1:-1]+.25*line[2:]
    return path.round(3).tolist(),ticks


def plan(fs,a,b,j,k,l,t,end,side,scans):
    result=trace(scans,side,j//11,point(fs[t],j))
    if not result:return
    path,ticks=result
    updates={}
    for i in range(a,t):
        xy=path[max(0,i-b)]
        if any(m!=j and distance(xy,point(fs[i],m))<1.6 for m in range(11*(j//11),11*(j//11)+11)):
            return
        updates[i,j]=xy
    if j!=k:
        for i in range(a,end):
            updates[i,k]=point(fs[i],j)[:2] if i<=l else between(
                point(fs[l],j)[:2],point(fs[end],k)[:2],(i-l)/(end-l))
    for (i,m),xy in updates.items():
        dest=updates.get((i+1,m),point(fs[i+1],m))
        if distance(xy,dest)>2.98:return
        if any(r not in (j,k) and distance(xy,point(fs[i],r))<.55 and
               distance(xy,point(fs[i],r))+1e-4<distance(point(fs[i],m),point(fs[i],r))
               for r in range(11*(j//11),11*(j//11)+11)):
            return
    return updates,[b+i for i in ticks]


def apply(fs,a,b,scans,stats):
    for j,k,l,t,end,side in list(candidates(fs,a,b)):
        result=plan(fs,a,b,j,k,l,t,end,side,scans[:t-b])
        if not result:continue
        updates,ticks=result
        fs[a]['keeper_evidence']=[b,scans]
        for (i,m),xy in updates.items():
            f=fs[i]
            p=slot(f,m)
            from copy import deepcopy
            prior=f.setdefault('keeper_prior',dict(players={},motion=f.get('motion30'),
                                  supports=deepcopy(f['supports'])))
            prior['players'][str(m)]=p[:]
            p[:]=[-100-m%11,*xy,6,a]
            if 'motion30' in f:f['motion30']=[r for r in f['motion30'] if r[0]!=m]
            f.setdefault('keeper_repair',{})[str(m)]=[a,j,k,l,t,end,side,ticks if m==j else [l,end]]
            f['supports']['team' if m<11 else 'other'][str(p[0])]=ticks if m==j else [l,end]
            stats['keeper_path' if j==m else 'outfield_relocated']+=1


def recover(fs,rows,radar,stats):
    if radar is None:return
    for ko,g in groupby(range(len(fs)),lambda t:fs[t].get('camera_mode')=='kickoff'):
        if not ko:continue
        ids=list(g)
        a,b=ids[0],ids[-1]+1
        cases=list(candidates(fs,a,b))
        if not cases:continue
        scans=[]
        for i in range(b,max(case[3] for case in cases)):
            d=read(rows,i,radar)
            d[:,:2]/=METRES
            scans.append(d.round(4).tolist())
        apply(fs,a,b,scans,stats)


def restore_and_check(frames):
    """Audit the original assignments and replay every replacement from evidence."""
    from copy import deepcopy
    from collections import Counter
    base=list(frames)
    proofs=[]
    touched=set()
    for i,f in enumerate(frames):
        if 'keeper_evidence' in f:proofs.append((i,*f['keeper_evidence']))
        if 'keeper_prior' not in f:
            assert 'keeper_repair' not in f and 'keeper_evidence' not in f
            continue
        touched.add(i)
        row=base[i]=deepcopy(f)
        old=row.pop('keeper_prior')
        row['supports']=old['supports']
        row.pop('keeper_repair')
        row.pop('keeper_evidence',None)
        for j,p in old['players'].items():slot(row,int(j))[:]=p
        if old['motion'] is not None:row['motion30']=old['motion']
    replay=list(base)
    for a,b,scans in proofs:
        assert all(12<=x<=210 and 9<=y<=119 and s in (0,1,2) and 185<=q<=255
                   and 3<=h<=5 for scan in scans for x,y,s,q,h in scan)
        assert all(f.get('camera_mode')=='kickoff' for f in base[a:b])
        assert base[b].get('camera_mode')!='kickoff'
        replay[a:b+len(scans)]=deepcopy(base[a:b+len(scans)])
        apply(replay,a,b,scans,Counter())
    assert touched=={i for i,f in enumerate(replay) if 'keeper_prior' in f}
    assert all(replay[i]==frames[i] for i in touched)
    return base
