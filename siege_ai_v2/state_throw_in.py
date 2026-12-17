"""Recognise a near-side throw from the sustained hold and subsequent release."""
import numpy as np
from .state_geometry import Pose,ORIGIN,METRES
from .continuous_replay import shots


def collect(rows,a,b):
    ticks=[]
    for t in range(a,b+1):
        players=[p[:4] for p in rows[5*t+2-t%2][3] if p[1]>=450 and p[3]>=.55 and 27<=p[2]<=62]
        scans=[[p for p in r[1] if p[1]>=230 and p[2]>=.35] for r in rows[5*t:5*t+5]]
        ticks.append([players,scans])
    return ticks


def departures(ticks):
    # Three consecutive video detections moving from the hand into the pitch.
    for i,(_,scans) in enumerate(ticks[:-3]):
        for x,y,q in scans[2]:
            if y<430 or q<.8 or not 100<x<860:continue
            for u,v,r in ticks[i+1][1][2]:
                if r<.75 or not 12<y-v<65 or abs(x-u)>125:continue
                for a,b,s in ticks[i+2][1][2]:
                    if s<.75 or not 10<v-b<65 or abs(a-u)>125:continue
                    if np.hypot(a-2*u+x,b-2*v+y)>38:continue
                    mid=ticks[i][1][3:]+ticks[i+1][1][:2]
                    if sum(any(c>.6 and np.hypot(j-(x+(u-x)*k/5),l-(y+(v-y)*k/5))<11
                               for j,l,c in scan) for k,scan in enumerate(mid,1))<3:continue
                    yield i,x,y


def detect(fs,ticks,model):
    for i,x,y in departures(ticks):
        if i<9:continue
        feet={}
        hits={}
        last=None
        for t in range(i,max(-1,i-43),-1):
            if not fs[t].get('camera_pose') or t<i and fs[t+1]['cut']:break
            cx,cy,s,e=fs[t]['camera_pose']
            cam=Pose(np.array([cx,cy]),s,model['lens'],model['ratio'],e)
            body,scans=ticks[t]
            options=[]
            for u,v,h,q in body:
                pos=cam.ground([u,v])
                if not 67.7<pos[1]<73 or not 4<pos[0]<101:continue
                if last is None:
                    if abs(x-u)>26 or not .55*h<v-y<1.6*h:continue
                elif abs(pos[0]-last)>1.25 or abs(pos[0]-feet[i])>2.2:continue
                peaks=[c for scan in scans for a,b,c in scan
                       if abs(a-u)<22 and .32*h<v-b<1.55*h]
                options.append((max(peaks,default=0),q,float(pos[0])))
            if not options:
                if last is None or min(feet)-t>=3:break
                continue
            strength,q,last=max(options)
            feet[t]=last
            if strength>=.66:hits[t]=strength
        if not hits or i not in hits:continue
        start=min(hits)
        if i-start<9 or len(hits)<6 or len(feet)<.7*(i-start+1):continue
        if max(np.diff(sorted(hits)))>8:continue
        if np.ptp([p for t,p in feet.items() if t>=start])>2.6:continue
        yield start,i,feet,sorted(hits)


def find(fs,rows,model):
    for a,b in shots(fs,True):
        if b-a<14:continue
        ticks=collect(rows,a,b-1)
        for start,end,feet,hits in detect(fs[a:b],ticks,model):
            yield a+start,a+end,{a+t:x for t,x in feet.items() if t>=start},[a+h for h in hits]


def plan(fs,ticks,model):
    for start,end,feet,hits in detect(fs,ticks,model):
        if not any(f['ball'][2]==7 for f in fs[start:end+1]):continue
        # The game can reset the ball during a fade before a throw. Never
        # treat a path through that transition as observed gameplay.
        left=start-1
        while left>=0 and start-left<=20 and fs[left]['ball'][2] in (2,5,6,7):left-=1
        right=end+1
        while right<len(fs) and right-end<=6 and fs[right]['ball'][2] in (2,5,6,7):right+=1
        if left<0 or right>=len(fs) or right-end>6 or start-left>20:continue
        if any(f.get('flight3d') or f.get('goal_region') or f.get('contact_motion') or f.get('restart')
               for f in fs[left:right+1]):continue
        if any(f['ball'][2] in (1,3) for f in fs[start:end+1]):continue
        if min(f['ball'][1] for f in fs[start:end+1])>98:continue
        if not (fs[right]['ball'][2]==4 and 80<fs[right]['ball'][1]<116):continue
        ts=sorted(t for t in feet if t>=start)
        xs=np.interp(np.arange(start,end+1),ts,[feet[t] for t in ts])
        marks=np.column_stack([xs/METRES[0]+ORIGIN[0],np.full(len(xs),117.)])
        path=np.vstack([np.linspace(fs[left]['ball'][:2],marks[0],start-left+1)[:-1],marks,
                        np.linspace(marks[-1],fs[right]['ball'][:2],right-end+1)[1:]])
        if np.linalg.norm(np.diff(path,axis=0)*METRES,axis=1).max()>6.8:continue
        # Verify the exit actually coincides with the existing camera track.
        cx,cy,s,e=fs[right].get('camera_pose') or [None]*4
        if cx is None:continue
        cam=Pose(np.array([cx,cy]),s,model['lens'],model['ratio'],e)
        uv=cam.project([*((path[-1]-ORIGIN)*METRES),0])
        if not any(q>.7 and np.linalg.norm(uv-[x,y])<40 for x,y,q in ticks[right][1][2]):continue
        screen={}
        for t in ts:
            cx,cy,s,e=fs[t]['camera_pose']
            cam=Pose(np.array([cx,cy]),s,model['lens'],model['ratio'],e)
            u,v,h,_=min(ticks[t][0],key=lambda p:abs(cam.ground(p[:2])[0]-feet[t]))
            pts=[(q,x,y) for scan in ticks[t][1] for x,y,q in scan if abs(x-u)<22 and .32*h<v-y<1.55*h]
            screen[t]=list(max(pts)[1:]) if pts else [u,v-h]
        for t in range(end+1,right):
            prior=screen[t-1]
            pts=[(q,x,y) for x,y,q in ticks[t][1][2] if q>.65 and 5<prior[1]-y<75 and abs(x-prior[0])<130]
            if not pts:break
            screen[t]=list(max(pts)[1:])
        if right-1 not in screen:continue
        screen[right]=uv.tolist()
        ids=sorted(screen)
        uv=np.column_stack([np.interp(np.arange(start,right+1),ids,z) for z in zip(*(screen[i] for i in ids))])
        yield left,right,start,end,hits,path.round(3).tolist(),uv.round(2).tolist()


def apply(fs,offset,result,data):
    left,right,start,end,hits,path,uv=result
    for i in range(left,right+1):
        t=i+offset
        f=fs[t]
        prior={k:f[k] for k in ('ball','supports','motion30') if k in f}
        row=dict(f,throw_prior=prior)
        if left<i<right:
            row['ball']=[*path[i-left],7 if i<start else 6]
            row['supports']=dict(f['supports'],ball=[offset+h for h in hits])
        if i>=start:
            row['throw_pixel']=uv[i-start]
            row['throw_stage']='holding' if i<=end else 'released'
        if i<right and 'motion30' in row:row['motion30']=[r for r in row['motion30'] if r[0]!=22]
        fs[t]=row
    fs[offset+left]['throw_fit']=data


def recover(fs,rows,model,stats):
    for a,b in shots(fs,True):
        if b-a<14:continue
        ticks=collect(rows,a,b-1)
        for result in list(plan(fs[a:b],ticks,model)):
            l,r,start,end,hits,*_=result
            if any('throw_prior' in f for f in fs[a+l:a+r+1]):continue
            u=max(0,min(l,end-42))
            v=min(b-a,max(r+1,end+4))
            proof=[a+u,ticks[u:v],model,a+end]
            stats['throw_holds']+=1
            stats['throw_recovered']+=sum(f['ball'][2]==7 for f in fs[a+start:a+r])
            stats['throw_withdrawn']+=sum(f['ball'][2]!=7 for f in fs[a+l+1:a+start])
            apply(fs,a,result,proof)


def restore_and_check(frames,rows=None,model=None):
    if not any('throw_prior' in f or 'throw_fit' in f or 'throw_pixel' in f for f in frames):return frames
    base=[]
    for f in frames:
        if 'throw_prior' in f:
            f=f.copy()
            f.update(f.pop('throw_prior'))
            for key in ('throw_fit','throw_pixel','throw_stage'):f.pop(key,None)
        assert not any(k.startswith('throw_') for k in f)
        base.append(f)
    replay=base.copy()
    for i,f in enumerate(frames):
        if 'throw_fit' not in f:continue
        a,ticks,lens,end=f['throw_fit']
        b=a+len(ticks)
        assert 0<=a<b<=len(base) and list(shots(base[a:b],True))==[(0,b-a)]
        if rows is not None:assert ticks==collect(rows,a,b-1) and lens==model
        candidates=[p for p in plan(base[a:b],ticks,lens) if p[0]+a==i and p[3]+a==end]
        assert len(candidates)==1
        apply(replay,a,candidates[0],f['throw_fit'])
    assert replay==frames
    return base
