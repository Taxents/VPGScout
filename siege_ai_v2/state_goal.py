"""Use a later sustained score change to reject false penalty-mark returns.

After the crossing the goal mouth is only a spatial region. Never award
possession, a shot, or a scorer from the display correction.
"""
import numpy as np
from .state_geometry import METRES,ORIGIN
from .replay_motion import distance
from .state_graph import DIRECT


def crossing(fs,tick):
    for t in range(max(2,tick-36),min(len(fs),tick+1)):
        ids=[u for u in range(max(t-3,0),t+1) if fs[u]['live'] and fs[u]['ball'][2] in DIRECT][-3:]
        if len(ids)<3 or ids[-1]!=t or ids[-2]!=t-1:continue
        if any(not f['live'] or f['cut'] for f in fs[ids[0]+1:t+1]):continue
        pts=[fs[u] for u in ids]
        xy=(np.array([f['ball'][:2] for f in pts])-ORIGIN)*METRES
        side=1 if xy[-1,0]>52.5 else -1
        to_line=((105 if side==1 else 0)-xy[-1,0])*side
        if not -.65<=to_line<=2.6:continue
        velocity=xy[-1]-xy[-2]
        if min(np.diff(xy[:,0])*side/np.diff(ids))<1.8 or max(np.linalg.norm(np.diff(xy,axis=0),axis=1)/np.diff(ids))>7.4:continue
        y=xy[-1,1]+velocity[1]*max(0,to_line)/(side*velocity[0])
        if abs(y-34)>4.1:continue
        return t,side,float(np.clip(y,30.5,37.5)),ids


def recover(fs,changes,stats):
    for change in changes:
        score=change.get('score')
        if not score or 'timestamp_s' not in change:continue
        tick=round(float(change['timestamp_s'])*6)
        if not 0<=tick<len(fs):continue
        shot=crossing(fs,tick)
        if not shot:continue
        t,side,y,ids=shot
        end=next((v for v in range(t+1,min(t+61,len(fs))) if not fs[v]['live']),None)
        if end is None or end<tick-3 or end-t<6:continue
        if any(f.get('restart') or f['ball'][2] in (1,3) for f in fs[t+1:end]):continue
        line=208 if side==1 else 14
        # A camera run on the painted mark cannot be the continuation of
        # an observed shot through the goal line. Preserve the original pixels.
        mark=[line-side*11/METRES[0],64]
        locks=[i for i in range(t+1,min(t+10,end)) if fs[i]['ball'][2]==4
               and distance(fs[i]['ball'],mark)<1.35]
        replace=len(locks)>=3 and locks[-1]-locks[0]<=5
        target=[line+side,round(y/METRES[1]+ORIGIN[1],3)]
        if replace and any(f['cut'] or f.get('flight3d') or f.get('two_sided',{}).get('22')
                           or f.get('reconstruction',{}).get('22') for f in fs[t+1:locks[-1]+1]):continue
        if replace and any(f['live'] and f['ball'][2] in DIRECT and i>locks[-1]
                           for i,f in enumerate(fs[:end])):continue
        for i in range(t+1,end):
            f=fs[i]
            p=f['ball']
            if p[2]!=7 and (not replace or p[2] not in (2,4,5,6)):continue
            if '22' in f.get('reconstruction',{}) or '22' in f.get('two_sided',{}):continue
            if not replace:
                # The last measured position may already include a net bounce.
                if distance(fs[i-1]['ball'],[line,64])>5.5:continue
                target=[line,round(float(np.clip(fs[i-1]['ball'][1],59,69)),3)]
            if not f['cut'] and distance(fs[i-1]['ball'],target)>7.35:continue
            previous=p[:3]
            f['goal_region']=True
            f['goal_context']=[tick,score,t,side,previous]
            if p[2]==7:
                # The scoreboard does not reveal what happens during celebration.
                p[:2]=target
                f['supports']['ball']=[t]
                stats['goal_guides']+=1
            else:
                meta=dict(method='goal_line',anchors=[[v,22] for v in ids],
                          previous=previous,score_tick=tick,locks=locks)
                f.setdefault('reconstruction',{})['22']=meta
                f.setdefault('supports',{})['ball']=ids
                p[:3]=[*target,6]
                stats['goal_corrections']+=1
