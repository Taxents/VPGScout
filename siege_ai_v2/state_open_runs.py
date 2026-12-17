"""Assign unused radar and foot tracks during camera resets.

An anonymous run can start or end freely at a cut. Inside a shot its neighbours
are hard constraints. Solve complete paths before committing any observation.
"""
from itertools import groupby
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import METRES
from .state_fades import combine
from .state_observations import pairs
from .state_tracklets import nearby


def scans(info):
    result=[]
    for raw,cam,extra in zip(info['dots'][1:-1],info['cameras'],info['supplement'],strict=True):
        radar=np.asarray(raw,float)
        dots=combine(radar,cam)
        # Keep a camera foot when available. Require a radar peak for every node.
        dots=dots[:len(radar)]
        peer=np.asarray(extra[1],float).reshape(-1,5)
        peer=peer[peer[:,3]>=220]
        peer[:,:2]*=METRES
        distance=cdist(radar[:,:2],peer[:,:2])
        distance[radar[:,2,None]!=peer[:,2]]=1e4
        votes=np.zeros(len(dots))
        for j,k in pairs(distance,1.8):
            if np.linalg.norm(dots[j,:2]-peer[k,:2])<2.2:votes[j]=1
        result.append(np.c_[dots[:,:3],votes,dots[:,3]<=100,radar[:,3]])
    return result


def original(f):
    if 'run_prior' not in f:return f
    row=f.copy()
    row.update(row.pop('run_prior'))
    row.pop('open_runs',None)
    row.pop('open_version',None)
    return row


def apply(frames,info,runs,stats):
    from .state_motion import measure
    a,b=info['span']
    # Preserve the incoming subframe curve unless its endpoint changes.
    start=a if frames[a]['cut'] else a-1
    trial=[f.copy() for f in frames[start:b]]
    def edit(t):
        f=trial[t-start]
        if 'run_prior' not in f:
            fields=['team','other','supports']
            if 'motion30' in f:fields.append('motion30')
            f['run_prior']={key:f[key] for key in fields}
            for side in ('team','other'):f[side]=f[side].copy()
            f['supports']={k:v.copy() for k,v in f['supports'].items()}
        return f
    edit(a)['open_runs']=runs
    for j,l,r,path,hits in runs:
        side=('team','other')[j//11]
        for t,xy in enumerate(path,a+l):
            f=edit(t)
            p=f[side][j%11]
            if p[3]!=7:raise ValueError('Occupied slot')
            f[side][j%11]=[p[0],*xy,6,p[4]]
            f['supports'][side][str(p[0])]=[a+l+k for k in hits]
        for t in range(max(start,a+l-1),a+r):
            if any(k==j for k,_ in frames[t].get('motion30',())):
                row=edit(t)
                row['motion30']=[p for p in row['motion30'] if p[0]!=j]
    stop=b
    while stop<len(frames) and frames[stop-1].get('flight3d',{}).get('samples'):stop+=1
    before=measure(frames[start:stop])
    after=measure(trial+frames[b:stop])
    if after['player_jumps'] or after['overlap']>before['overlap']:return False
    frames[start:b]=trial
    stats['open_run_estimates']+=sum(r-l for _,l,r,_,_ in runs)
    stats['open_run_hits']+=sum(len(h) for *_,h in runs)
    return True


def recover(frames,stats,version=2):
    for i,f in enumerate(frames):
        info=f.get('fade',{}).get('proof')
        if not info or 'supplement' not in info:continue
        a,b=info['span']
        if a!=i or b-a<5:continue
        runs=solve(frames,info,version)
        if runs and apply(frames,info,runs,stats) and version==2:
            frames[a]['open_version']=version


def restore_and_check(frames):
    from collections import Counter
    base=[original(f) for f in frames]
    assert all('open_runs' not in f and 'open_version' not in f for f in base)
    replay=base.copy()
    version=next(f.get('open_version',1) for f in frames if 'open_runs' in f)
    assert version in (1,2)
    recover(replay,Counter(),version)
    assert replay==frames
    return base


def options(xy,weak,views):
    result=[]
    for i,scan in enumerate(views):
        free=cdist(scan[:,:2],xy[i,~weak[i]]).min(1,initial=100)>1.65
        sep=cdist(scan[:,:2],scan[:,:2])
        np.fill_diagonal(sep,100)
        free&=(sep.min(1,initial=100)>1.35)&(scan[:,5]>=220)
        result.append(scan[free])
    return result


def best(xy,j,l,r,views,left,right,partial=False,version=2,radar_only=False):
    # Dynamic programming over all unused detections with up to 3 missing
    # readings per edge. A slow detector cannot explain a teleport.
    obs=[v[v[:,2]==j//11] for v in views[l:r]]
    if partial:
        obs=[np.vstack([v,[*xy[l+i,j],j//11,0,0,0]]) for i,v in enumerate(obs)]
    n=r-l
    costs=[]
    back=[]
    for i,v in enumerate(obs):
        p=v[:,:2]
        score=np.full(len(p),-np.inf)
        link=np.full((len(p),2),-1,int)
        if i<=2:
            d=np.linalg.norm(p-left,axis=1) if left is not None else np.zeros(len(p))
            score=np.where(d<=2.1*(i+1),-1.6*i-.24*d*d/(i+1),-np.inf)
            if partial and i:score[-1]=-np.inf
        for h in range(max(0,i-4),i):
            if not len(obs[h]):continue
            dt=i-h
            d=cdist(p,obs[h][:,:2])
            c=costs[h][None,:]-.22*d*d/dt-1.45*(dt-1)
            c[d>2.05*dt]=-np.inf
            if partial:
                if dt>1:
                    c[-1,:]=-np.inf
                    c[:,-1]=-np.inf
                else:
                    c[-1,-1]=costs[h][-1]
                    c[-1,:-1]-=2.2
                    c[:-1,-1]-=2.2
            k=c.argmax(1)
            z=c[np.arange(len(p)),k]
            better=z>score
            score[better]=z[better]
            link[better,0]=h
            link[better,1]=k[better]
        drift=np.linalg.norm(p-xy[l+i,j],axis=1)
        # A placeholder with an open end is a poor location prior.
        prior=.025 if version==2 and (left is None or right is None) else .065
        benefit=1.6+1.1*v[:,3]+.75*v[:,4]-prior*np.minimum(drift,15)
        if partial:benefit[-1]=0
        costs.append(score+benefit)
        back.append(link)
    choices=[]
    for i in range(n-3,n):
        d=np.linalg.norm(obs[i][:,:2]-right,axis=1) if right is not None else np.zeros(len(obs[i]))
        for k in np.flatnonzero(d<=2.1*(n-i)):
            choices.append((costs[i][k]-1.6*(n-1-i)-.24*d[k]**2/(n-i),i,k))
    if not choices:return
    score,i,k=max(choices)
    if score<(4 if partial else n*.7):return
    hits={}
    while i>=0:
        hits[int(i)]=obs[i][k]
        i,k=back[i][k]
    if partial:
        groups=[]
        for actual,group in groupby(sorted(hits),lambda i:hits[i][5]>0):
            ids=list(group)
            if actual and len(ids)>=5:groups.append((ids[0]+l,ids[-1]+1+l))
        return groups
    if len(hits)<max(5,n*.68):return
    keys=sorted(hits)
    if left is None and keys[0]!=0 or right is None and keys[-1]!=n-1:return
    if radar_only:
        # A single detector needs a longer run and consistent motion on
        # alternating ticks. Do not mark temporal agreement as a second view.
        if len(keys)<max(7,.8*n) or np.median([v[5] for v in hits.values()])<232:return
        errors=[]
        for t in keys:
            if t-1 in hits and t+1 in hits:
                errors.append(np.linalg.norm(hits[t][:2]-(hits[t-1][:2]+hits[t+1][:2])/2))
        if len(errors)<max(3,n*.4) or np.percentile(errors,90)>1.05:return
    elif sum(bool(v[3] or v[4]) for v in hits.values())<max(2,.25*n):return
    anchors=[hits[i][:2] for i in keys]
    if left is not None:
        anchors.insert(0,left)
        keys.insert(0,-1)
    if right is not None:
        anchors.append(right)
        keys.append(n)
    t=np.arange(keys[0],keys[-1]+1)
    pos=np.array([np.interp(t,keys,v) for v in np.array(anchors).T]).T
    if left is not None and l>=2:
        pos=np.vstack([xy[l-2,j],pos])
        t=np.r_[-2,t]
    if right is not None and r+1<len(xy):
        pos=np.vstack([pos,xy[r+1,j]])
        t=np.r_[t,n+1]
    active=(t>=0)&(t<n)
    D=np.diff(np.eye(len(t)),2,axis=0)
    A=D[:,active]
    pos[active]-=np.linalg.solve(np.eye(n)+1.4*A.T@A,1.4*A.T@D@pos)
    moving=active[1:]|active[:-1]
    if np.linalg.norm(np.diff(pos,axis=0)[moving],axis=1).max()>2.15:return
    if np.linalg.norm(np.diff(pos,2,axis=0),axis=1).max()>1.45:return
    path=pos[active]
    if max(np.linalg.norm(path[i]-v[:2]) for i,v in hits.items())>1.3:return
    return score,path,sorted(hits)


def solve(frames,info,version=2):
    a,b=info['span']
    if not 0<a<b<len(frames) or not frames[b]['cut']:return []
    if not frames[a]['cut'] and not frames[a-1]['live']:return []
    if any(not f['live'] or (i and f['cut']) for i,f in enumerate(frames[a:b])):return []
    data=np.array([[p[1:4] for s in ('team','other') for p in f[s]] for f in frames[a:b]])
    xy=data[:,:,:2]*METRES
    weak=data[:,:,2]==7
    views=options(xy,weak,scans(info))
    def coord_for(j,t):
        if a<=t<b:return xy[t-a,j].copy()
        return np.array(frames[t][('team','other')[j//11]][j%11][1:3])*METRES

    def section(j,l,r):
        left=None if frames[a+l]['cut'] else coord_for(j,a+l-1)
        right=None if frames[a+r]['cut'] else coord_for(j,a+r)
        return j,l,r,left,right

    runs=[]
    for j in range(22):
        for flag,group in groupby(range(len(data)),lambda i:weak[i,j]):
            if not flag:continue
            ids=list(group)
            if len(ids)<5:continue
            l,r=ids[0],ids[-1]+1
            runs.append(section(j,l,r))
    result=[]
    while runs:
        proposals=[]
        for k,(j,l,r,left,right) in enumerate(runs):
            fit=best(xy,j,l,r,views,left,right,version=version)
            pieces=[(l,r,fit)] if fit else []
            if not fit:
                for u,v in best(xy,j,l,r,views,left,right,True,version) or []:
                    _,_,_,before,after=section(j,u,v)
                    candidate=best(xy,j,u,v,views,before,after,version=version)
                    if candidate:pieces.append((u,v,candidate))
            for u,v,(score,path,hits) in pieces:
                start,end=max(0,u-1),min(len(xy),v+1)
                before=nearby(xy,j,start,end)
                new=xy.copy()
                new[u:v,j]=path
                if np.any(nearby(new,j,start,end)<np.minimum(.72,before)-1e-6):continue
                proposals.append((score,k,u,v,path,hits))
        if not proposals:break
        score,k,l,r,path,hits=max(proposals,key=lambda x:x[0])
        j,u,v,_,_=runs.pop(k)
        xy[l:r,j]=path
        if l-u>=5:runs.append(section(j,u,l))
        if v-r>=5:runs.append(section(j,r,v))
        for t,p in enumerate(path,l):
            v=views[t]
            views[t]=v[np.linalg.norm(v[:,:2]-p,axis=1)>1.65]
        result.append([j,l,r,(path/METRES).round(3).tolist(),hits])
    return result
