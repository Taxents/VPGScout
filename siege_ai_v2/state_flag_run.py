"""Estimate a far-left corner run-up using relative boot/ball displacement.

Both feeds must independently locate the departing player after the kick.
The pitch detector is weak on the apron, so use a repeated relative pose,
never a single person box. Positions remain anonymous estimates.
"""
import numpy as np
from .pitch_first import METRES


def collect(rows,a,kick):
    samples = []
    for t in range(a,a+kick):
        pairs = []
        for row in rows[5*t:5*t+5]:
            for x,y,q in row[1]:
                if not (q>=.65 and 0<y<115 and 0<x<470):
                    continue
                for u,v,h,s,*_ in row[3] or []:
                    if 30<=h<=44 and s>=.28 and 23<x-u<55 and 3<=v-y<=16:
                        pairs.append([x,y,q,u,v,h,s])
        samples.append(pairs)
    return samples


def estimate(proof):
    k = proof['kick']
    records = proof['flag_pairs']
    if not 16<=k<=54 or len(records)!=k:
        return
    anchors = {}
    for i,group in enumerate(records):
        offsets = []
        for x,y,q,u,v,h,s in group:
            if not (0<x<470 and 0<y<115 and .65<=q<=1 and 30<=h<=44 and
                    .28<=s<=1 and 23<x-u<55 and 3<=v-y<=16):
                return
            offsets.append([(x-u)/h,(v-y)/h])
        if offsets and np.max(np.ptp(offsets,axis=0))<.2:
            anchors[i] = np.median(offsets,axis=0)
    if len(anchors)<max(10,.35*k) or min(anchors)>6 or max(anchors)<k-7:
        return
    baseline = np.array([v for i,v in anchors.items() if i<k-4])
    dx,dy = np.median(baseline,axis=0)
    if not (.85<dx<1.2 and .13<dy<.35) or np.median(np.abs(baseline-[dx,dy]))>.09:
        return
    # Nominal player height gives the local image scale. The ball is
    # inside the corner arc. Use conservative bounds at the field edge.
    offset = np.array([.35-dx*1.8,.85+dy*1.8/.43])
    start = np.maximum([11,11],[14,11]+offset/METRES)*METRES
    return start,anchors


def repair(info,path,weak,supports):
    if info.get('transition')!='corner' or not info.get('original_cut'):
        return
    k = info['kick']
    if k+4>len(weak) or not info['peaks'][0] or np.linalg.norm(
            (np.array(info['peaks'][0][:2])-[14,11])*METRES)>2:
        return
    fit = estimate(info)
    if not fit:
        return
    start,anchors = fit
    origin = np.array([13,13])*METRES
    options = []
    for j in range(22):
        if not weak[:k,j].all() or any((i,j) in supports for i in range(k)):
            continue
        if np.linalg.norm(path[1:k+1,j]-origin,axis=1).max()>1.5:
            continue
        exit_i = next((i for i in range(k,k+3) if (i,j) in supports),None)
        if exit_i is None or np.linalg.norm(path[exit_i+1,j]-origin)>2.2:
            continue
        confirmed = []
        for feed in range(2):
            votes = []
            for i in range(k,k+4):
                dots = [r for r in info['supplement'][i][feed]
                        if r[2]==j//11 and np.linalg.norm(r[:2]*METRES-origin)<3]
                if len(dots)==1 and np.linalg.norm(dots[0][:2]*METRES-path[i+1,j])<1.5:
                    votes.append(i)
            confirmed.append(votes)
        if all(confirmed) and min(abs(l-r) for l in confirmed[0] for r in confirmed[1])<=1:
            options.append((j,exit_i))
    if len(options)!=1:
        return
    j,end = options[0]
    if any((i,j) in supports or not weak[i,j] for i in range(k,end)):
        return
    pos = np.tile(start,(end+1,1))
    pos[k-4:k+1] = np.linspace(start,origin,5)
    pos[k:] = np.linspace(origin,path[end+1,j],end-k+1) if end>k else path[end+1,j]
    if np.linalg.norm(np.diff(pos,axis=0),axis=1).max()>1.4:
        return
    if np.min(np.linalg.norm(np.delete(path[1:end+1],j,axis=1)-pos[:-1,None],axis=2))<1.5:
        return
    path[1:end+1,j] = pos[:-1]
    for i in range(end):
        supports[i,j] = [0,end,0 if i in anchors else -1,8]
