"""Kickoff recovery from stationary centre and post-release evidence."""
import numpy as np
from .continuous_replay import shots
from .replay_motion import distance
from .state_graph import SIDES,DIRECT


def centre(f):
    return any(p[3] in DIRECT and distance(p[1:3],(111,64))<1.6
               for k in SIDES for p in f[k])


def starts(frames):
    for lo,hi in shots(frames,True):
        if hi-lo<6:continue
        f=frames[lo]
        if f.get('restart',[None])[0]=='kickoff':
            ticks=f['restart'][1]
            end=min(hi,max(ticks)+1)
            if end-lo>=6:yield lo,end,hi,ticks,False
            continue
        limit=min(hi,lo+40)
        # Screen-space scoreboard remnants are often seen as stationary balls.
        bad=[i for i in range(lo,limit) if frames[i]['ball'][2]==4
             and 85<frames[i]['ball'][0]<137 and 90<frames[i]['ball'][1]<112]
        if len(bad)<2 or min(bad)>lo+4:continue
        if max(distance(frames[t]['ball'],frames[bad[0]]['ball']) for t in bad)>1.65:continue
        end=next((i for i in range(max(bad)+1,limit) if frames[i]['ball'][2] in DIRECT),hi)
        if end-lo>40 or end-lo<6:continue
        if end<hi and distance(frames[end]['ball'],(111,64))>3.5:continue
        if any(frames[i]['ball'][2] in (1,3) for i in range(lo,end)):continue
        ticks=[t for t in range(lo,end) if centre(frames[t])]
        if len(ticks)<max(3,(end-lo)*.36):continue
        # The two sides must occupy opposite halves until release.
        sign=[]
        for t in ticks:
            med=[np.median([p[1] for p in frames[t][k] if p[3] in DIRECT] or [111]) for k in SIDES]
            if min(med)<100 and max(med)>122:sign.append(med[0]<med[1])
        if len(sign)<3 or len(set(sign))!=1:continue
        yield lo,end,hi,ticks,True


def recover(fs,stats):
    for lo,end,hi,ticks,repair in starts(fs):
        if repair:
            for t in range(lo,end):
                f=fs[t]
                f.setdefault('reconstruction',{})['22']=dict(method='centre',anchors=[[u,22] for u in ticks],
                        previous=f['ball'])
                f['ball']=[111,64,6]
                f['supports']['ball']=ticks
                f['camera_mode']='kickoff'
                stats['centre']+=1
        # Extrapolate only stable same-slot tracks near the confirmed setup.
        # An absent player with a moving or ambiguous first track stays unknown.
        for s,key in enumerate(SIDES):
            for j in range(11):
                times=[t for t in range(lo,min(hi,end+14)) if fs[t][key][j][3] in DIRECT][:5]
                if len(times)<4 or times[0]>end+5 or times[-1]-times[0]>8:continue
                points=[fs[t][key][j][1:3] for t in times]
                if max(distance(p,points[0]) for p in points)>1.85:continue
                if any(fs[t][key][j][4]!=fs[times[0]][key][j][4] for t in times):continue
                for t in range(min(times[0]-1,end-1),lo-1,-1):
                    p=fs[t][key][j]
                    if p[3]!=7:continue
                    target=points[0]
                    if distance(target,p[1:3])>2.65:continue
                    if any(k!=j and distance(target,q[1:3])<1.1 for k,q in enumerate(fs[t][key])):continue
                    if any(lo<=u<hi and distance(target,fs[u][key][j][1:3])>2.98 for u in (t-1,t+1)):continue
                    fs[t].setdefault('reconstruction',{})[str(11*s+j)]=dict(method='stationary',
                              anchors=[[u,11*s+j] for u in times],ticks=ticks,previous=p[1:4])
                    p[1:4]=[*target,6]
                    fs[t]['supports'][key][str(p[0])]=times
                    stats['stationary']+=1
