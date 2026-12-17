"""Identify a moving ball beyond the goal line during a penalty-mark false lock."""
import numpy as np
from .state_geometry import METRES,ORIGIN
from .replay_motion import distance


def outside_run(rows,cam,start,end,side):
    # Reject static paint, overlays and isolated peaks. Fit in image time.
    tracks=[]
    for i in range(5*start,5*end):
        candidates=[]
        for x,y,q in rows[i][1]:
            if q<.30 or not 125<y<405:continue
            g=cam.ground([x,y])
            outside=(g[0]-(105 if side==1 else 0))*side
            if 1<outside<10 and abs(g[1]-34)<14:
                candidates.append([i,x,y,q,*g.tolist()])
        for p in candidates:
            valid=[]
            for path in tracks:
                last=path[-1]
                dt=i-last[0]
                dx=side*(p[1]-last[1])
                dy=abs(p[2]-last[2])
                if 1<=dt<=6 and -3*dt<=dx<=9*dt and dy<=7*dt:
                    valid.append((abs(dx-3*dt)+dy+dt,path))
            if valid:min(valid,key=lambda v:v[0])[1].append(p)
            else:tracks.append([p])
    for path in sorted(tracks,key=len,reverse=True):
        if len(path)<15 or sum(p[3]>=.6 for p in path)<10:continue
        if side*(path[-1][1]-path[0][1])<48:continue
        if path[0][0]>5*start+18 or path[-1][0]<5*end-12:continue
        if any(side*(b[1]-a[1])<-6 for a,b in zip(path,path[1:])):continue
        return path


def recover(fs,rows,cams,stats):
    for t,cam in sorted(cams.items()):
        f=fs[t]
        if f['ball'][2]!=4 or t<10 or t+2>=len(fs):continue
        side=1 if f['ball'][0]>111 else -1
        mark=[189.5 if side==1 else 32.5,64]
        if distance(mark,f['ball'])>2.7:continue
        if fs[t-1]['ball'][2]!=7 or not fs[t+1]['live'] or fs[t+1]['ball'][2]!=4:continue
        if distance(f['ball'],fs[t+1]['ball'])>.85:continue
        a=t-1
        while a>0 and fs[a]['live'] and fs[a]['ball'][2]==7 and t-a<13:a-=1
        if not (4<=t-a<=12 and a in cams and fs[a]['ball'][2]==6 and fs[a+1]['cut']):continue
        if (fs[a]['ball'][0]-(208 if side==1 else 14))*side<-.4:continue
        u=a
        while u>0 and fs[u]['live'] and fs[u]['ball'][2]==6 and a-u<5:u-=1
        if u<1 or not fs[u]['live'] or fs[u]['ball'][2] not in (1,3,4):continue
        if (fs[a]['ball'][0]-fs[u]['ball'][0])*side<5:continue
        end=t+2
        while end<len(fs) and fs[end]['live'] and fs[end]['ball'][2]==7 and end-t<=5:end+=1
        if end>=len(fs) or not fs[end]['cut'] or end-t>5:continue
        if any(not f['live'] or f.get('stop') or f.get('restart') or f.get('flight3d')
               or '22' in f.get('reconstruction',{}) for f in fs[a+1:end]):continue
        if any(f['live'] and not a<i<end and any(a<v<end for v in f.get('supports',{}).get('ball',[]))
               for i,f in enumerate(fs)):continue
        flow=np.array([r[0] for r in rows[5*(a+1):5*end]])
        if not len(flow) or flow[:,2].min()<75 or flow[:,3].max()>10:continue
        if np.linalg.norm(cams[a].xy-cam.xy)>2.7 or abs(cam.scale-cams[a].scale)>.002:continue
        # The competing stationary peak must stay at the same image location.
        fixed=cam.project([*((np.array(f['ball'][:2])-ORIGIN)*METRES),0])
        lock=sum(any(q>.65 and np.linalg.norm(fixed-[x,y])<4 for x,y,q in r[1])
                 for r in rows[5*(a+1):5*(t+2)])
        if lock<16:continue
        path=outside_run(rows,cam,a+1,end,side)
        if not path:continue
        start=(np.array(fs[a]['ball'][:2])-ORIGIN)*METRES
        if np.linalg.norm(start-path[0][4:])>4*(path[0][0]/5-a):continue
        knots=np.array([[5*a+2,*start]]+[[v[0],*v[4:]] for v in path])
        samples=np.array([np.interp(5*np.arange(a+1,end)+2,knots[:,0],col) for col in knots[:,1:].T]).T
        if np.max(np.linalg.norm(np.diff(np.vstack([start,samples]),axis=0),axis=1))>5:continue
        for i,world in enumerate(samples,a+1):
            frame=fs[i]
            # Keep the direction visible at the map edge. Preserve the full
            # ground projection separately because the view crops the runoff.
            xy=(world/METRES+ORIGIN).round(3)
            xy[0]=np.clip(xy[0],11.5,210.5)
            frame.setdefault('reconstruction',{})['22']=dict(method='runoff',anchors=[[u,22]],
                previous=frame['ball'][:3],side=side,start=a,end=end,lock=lock,
                footprint=world.round(4).tolist(),peaks=path)
            frame['ball'][:3]=[*xy.tolist(),6]
            frame.setdefault('supports',{})['ball']=[u]
            stats['runoff']+=1
