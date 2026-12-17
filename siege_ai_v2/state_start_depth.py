"""Recover an isolated goalkeeper during an observed centre-circle setup.

A team can have exactly one occupant at the deep end of its half. Require
the same anonymous slot, an uninterrupted setup and a short run of strong
radar detections as soon as the scoreboard clears. Do not assign a name.
"""
from itertools import groupby
import numpy as np
from .state_geometry import METRES
from .state_hud import read, point
from .state_players import slot
from .replay_motion import distance


def track(snapshots,side,team):
    """Use one unambiguous end-of-pitch dot in each of three successive scans."""
    seq=[]
    for i,scan in enumerate(snapshots):
        dots=[p for p in scan if p[2]!=2]
        deep=[p for p in dots if (p[0]-111)*side>74 and abs(p[1]-64)<13]
        if len(dots)<12 or len(deep)!=1:
            if seq:break
            continue
        x,y,s,q,h=deep[0]
        if s not in (-1,team) or q<215 or h<3 or abs(y-64)>6 or abs(x-111)<84:
            if seq:break
            continue
        if seq and distance(seq[-1][1],[x,y])>1.55:break
        seq.append((i,[x,y]))
    if len(seq)<3 or seq[0][0]>1:return
    return seq


def estimate(fs,a,b,j,scans):
    if not (0<=a<b and b+5<=len(fs) and 6<=b-a<=48 and len(scans)==5):return
    if any(not f['live'] or (i and f['cut']) or f.get('fade') for i,f in enumerate(fs[a:b+5])):return
    if any(f.get('camera_mode')!='kickoff' or distance(f['ball'],[111,64])>.55
           or f['ball'][2]==7 for f in fs[a:b]):return
    if distance(fs[b]['ball'],[111,64])>4 or fs[b]['ball'][2] not in (1,3,4):return
    side=1 if point(fs[a],j)[0]>111 else -1
    for f in fs[a:b+5]:
        deep=[k for k in range(22) if (point(f,k)[0]-111)*side>70]
        if deep!=[j] or abs(point(f,j)[1]-64)>12:return
    seq=track(scans,side,j//11)
    if not seq:return
    # The other side must also have a deep occupant. The measured outfield
    # players establish direction independently of both keeper estimates.
    start=b+seq[0][0]
    f=fs[start]
    if sum((point(f,k)[0]-111)*side < -70 for k in range(22))!=1:return
    for team in (0,1):
        xs=[point(f,k)[0] for k in range(team*11,team*11+11)
            if point(f,k)[2] in (1,3,4)]
        if len(xs)<4 or (np.median(xs)-111)*side*(1 if team==j//11 else -1)<6:return
    if any(distance(point(fs[b+i],j),xy)>4.1 for i,xy in seq):return
    # The first radar measurement is at most one tick after release.
    # Hold that location while the ball is stationary. Follow the measured
    # trajectory once play begins, never feeding a forecast back as a hit.
    return [b+i for i,xy in seq],{**{t:seq[0][1] for t in range(a,start)},
                                  **{b+i:xy for i,xy in seq}}


def recover(fs,rows,radar,stats):
    for setup,g in groupby(range(len(fs)),lambda t:fs[t].get('camera_mode')=='kickoff'):
        if not setup:continue
        times=list(g)
        a,b=times[0],times[-1]+1
        if b+5>min(len(fs),len(rows)//5):continue
        scans=[]
        for t in range(b,b+5):
            readings=read(rows,t,radar)
            readings[:,:2]/=METRES
            scans.append(readings.round(4).tolist())
        for j in range(22):
            if point(fs[a],j)[2]!=7:continue
            result=estimate(fs,a,b,j,scans)
            if not result:continue
            anchors,targets=result
            selected={t:xy for t,xy in targets.items() if point(fs[t],j)[2]==7}
            if not selected:continue
            def pos(t):
                return selected.get(t,point(fs[t],j))
            if any(distance(pos(t),pos(t+1))>2.65 for t in range(a,max(selected)+1)):continue
            if any(k==j for f in fs[a-1:max(selected)+1] for k,row in f.get('motion30',[])):continue
            if a and not fs[a]['cut'] and fs[a-1]['live'] and distance(pos(a),pos(a-1))>2.65:continue
            fs[a]['release_scans']=scans
            for t,xy in selected.items():
                f=fs[t]
                p=slot(f,j)
                f.setdefault('reconstruction',{})[str(j)]=dict(method='release_depth',span=[a,b],
                        previous=p[1:4],anchors=[[u,j] for u in anchors])
                f['supports']['team' if j<11 else 'other'][str(p[0])]=anchors
                p[1:4]=[*xy,6]
                stats['release_depth']+=1


def verify(fs,i,j,anchors,meta):
    a,b=meta['span']
    scans=fs[a]['release_scans']
    assert all(12<=x<=210 and 9<=y<=119 and s in (-1,0,1,2) and 185<=q<=255 and 3<=h<=5
               for scan in scans for x,y,s,q,h in scan)
    ticks,targets=estimate(fs,a,b,j,scans)
    assert ticks==anchors and meta['anchors']==[[u,j] for u in ticks]
    assert meta['previous'][2]==7 and point(fs[i],j)==[*targets[i],6]
