"""Recover a high deflection immediately before a radar-confirmed clearance.

A radar peak can disagree with the ground projection by tens of metres.
Use it only if the implied heights agree with a common ballistic arc.
"""
import numpy as np
from .state_geometry import Pose,ORIGIN,METRES
from .state_arc import fit
from .replay_motion import distance


def windows(fs):
    for b,f in enumerate(fs):
        arc=f.get('flight3d',{})
        if not (b>=26 and arc.get('gravity') and arc['anchors'][0]==b and
                f['ball'][2]==1 and 2<arc['z']<9):continue
        for a in range(b-1,b-27,-1):
            r=fs[a]
            if (not r['live'] or fs[a+1]['cut'] or not r.get('camera_pose') or
                r.get('stop') or r.get('flight3d') or r.get('goal_region') or
                r.get('contact_motion') or r['ball'][2]==1):break
            if (b-a>=17 and fs[a-1]['live'] and not r['cut'] and
                not any(j==22 for j,_ in fs[a-1].get('motion30',[]))):yield a,b


def collect(rows,peer,radar,a,b,model):
    def peaks(row):return [p for p in row[1] if p[2]>=.59]
    return dict(lens=model['lens'],ratio=model['ratio'],
                main=[peaks(rows[5*i+2]) for i in range(a,b)],
                peer=[peaks(peer[5*i+2]) for i in range(a,b)],
                radar=[[list(map(int,p[:5])) for p in radar[i] if p[4]>=150] for i in range(a,b)])


def solve(fs,a,b,data):
    n=b-a
    if not (.0001<data['lens']<.003 and .2<data['ratio']<.85):return
    if any(len(data[key])!=n for key in ('main','peer','radar')):return
    if any(not (0<=x<960 and 0<=y<540 and .59<=q<=1)
           for key in ('main','peer') for scan in data[key] for x,y,q in scan):return
    cams=[Pose(np.array(x[:2]),x[2],data['lens'],data['ratio'],x[3])
          for x in (f['camera_pose'] for f in fs[a:b])]
    targets=[]
    for scan in data['radar']:
        pts=[(np.array([x,y])-ORIGIN)*METRES for x,y,u,v,q in scan
             if 12<=x<=211 and 8<=y<=119 and 0<=max(u,v)<=12 and 150<=q<=255]
        targets.append(pts[0] if len(pts)==1 else [np.nan,np.nan])
    radar=np.array(targets)
    if np.isfinite(radar[:,0]).sum()<5:return
    detections={}
    for i,(cam,scan) in enumerate(zip(cams,data['main'])):
        for x,y,q in scan:
            if not (25<x<935 and 40<y<410):continue
            g=cam.ground([x,y])
            # Penalty spots and the centre mark are persistent distractors.
            if not np.isfinite(radar[i,0]) and min(np.linalg.norm(g-[u,34]) for u in (11,52.5,94))<2.8:continue
            if np.isfinite(radar[i,0]):
                h,e=cam.lift([x,y],radar[i])
                if not (0<h<16 and e<1.6):continue
            detections[i]=g
            break
    # A stationary spot can outscore a ball crossing the same pixels.
    pixels={i:cams[i].project(np.r_[g,0]) for i,g in detections.items()}
    for i,uv in pixels.items():
        if i-1 in pixels and i+1 in pixels and abs(uv[1]-(pixels[i-1][1]+pixels[i+1][1])/2)>28:
            del detections[i]
    for contact in range(n-3,n-7,-1):
        times=np.array([i for i in detections if i<=contact-2])
        if len(times)<contact-3 or times[0]!=0 or times[-1]!=contact-2:continue
        seen=times[np.isfinite(radar[times,0])]
        if len(seen)<5 or np.ptp(seen)<6:continue
        trial=fit(times,np.array([detections[i] for i in times]),
                  np.array([cams[i].centre for i in times]),radar[times])
        if trial is None:continue
        path,h,g,e,r=trial
        if not (h[0]<3 and h.max()>6 and h[-1]<5 and h.max()-h[-1]>3):continue
        velocity=(path[-1]-path[0])/times[-1]
        vz=(h[-1]-h[0])/times[-1]+g*times[-1]/72
        def arc(t):return np.r_[path[0]+velocity*t,h[0]+vz*t-g*t*t/72]
        # Solve the touch time on the actual 30 Hz clock. A fifth of a
        # tracking tick matters for a rapidly departing clearance.
        end=np.r_[(np.array(fs[b]['ball'][:2])-ORIGIN)*METRES,fs[b]['flight3d']['z']]
        def trajectory(t,hit):
            if t<=hit:return arc(t)
            v=(t-hit)/(n-hit)
            pos=(1-v)*arc(hit)+v*end
            pos[2]+=fs[b]['flight3d']['gravity']*(t-hit)*(n-t)/72
            return pos
        options=[]
        for hit in contact+np.arange(-2,3)/5:
            if not .1<=arc(hit)[2]<=2.6:continue
            errors=[]
            for i in range(contact+1,n):
                uv=cams[i].project(trajectory(i,hit))
                errors.append(min((np.linalg.norm(uv-[x,y]) for x,y,q in data['main'][i] if q>=.8),default=999))
            if max(errors)<42:options.append((sum(errors),float(hit)))
        if not options:continue
        _,hit=min(options)
        touch=arc(hit)
        near=[np.linalg.norm((np.array(p[1:3])-ORIGIN)*METRES-touch[:2])
               for key in ('team','other') for p in fs[a+contact][key] if p[3]!=7
               ]
        if not near or min(near)>4:continue
        # Independently require the other camera to show rise and fall near
        # the primary apex. It need not use the same zoom or pan.
        apex=int(times[np.argmax(h)])
        other=[]
        for i in times:
            uv=cams[i].project(arc(i))
            candidates=[(np.linalg.norm(uv-[x,y]),y) for x,y,q in data['peer'][i] if q>=.8]
            if candidates and min(candidates)[0]<65:other.append([int(i),min(candidates)[1]])
        if len(other)<.7*len(times):continue
        top=min(other,key=lambda p:p[1])
        if abs(top[0]-apex)>3 or other[0][1]-top[1]<25 or other[-1][1]-top[1]<90:continue
        samples=np.array([trajectory(t/5,hit) for t in range(n*5+1)])
        if not np.isfinite(samples).all() or np.linalg.norm(np.diff(samples,axis=0),axis=1).max()>1.47:continue
        samples[:,:2]=samples[:,:2]/METRES+ORIGIN
        if distance(samples[0],fs[a-1]['ball'])>6:continue
        return dict(samples=samples.round(4).tolist(),contact=a+hit,
                    radar=(seen+a).tolist(),gravity=round(g,5),rays=len(times),
                    peer=len(other),error=round(e,4),residual=round(r,4))


def apply(fs,a,b,data,result):
    path=result['samples']
    for i in range(a,b):
        f=fs[i]
        k=(i-a)*5
        prior={key:f[key] for key in ('ball','supports','motion30') if key in f}
        arc=dict(z=path[k][2],samples=path[k+1:k+5],anchors=[a,b],deflection=True)
        row=dict(f,deflection_prior=prior,ball=[*path[k][:2],6],flight3d=arc,
                 supports=dict(f['supports'],ball=result['radar']))
        if 'motion30' in f:row['motion30']=[r for r in f['motion30'] if r[0]!=22]
        fs[i]=row
    fs[a]['deflection_fit']=[b,data,{k:v for k,v in result.items() if k!='samples'}]


def recover(fs,rows,peer,radar,model,stats):
    if peer is None or radar is None:return
    for a,b in list(windows(fs)):
        if any('deflection_prior' in f for f in fs[a:b]):continue
        data=collect(rows,peer,radar,a,b,model)
        result=solve(fs,a,b,data)
        if result:
            apply(fs,a,b,data,result)
            stats['deflection_estimates']+=b-a


def original(f):
    if 'deflection_prior' not in f:return f
    row=f.copy()
    row.update(row.pop('deflection_prior'))
    row.pop('deflection_fit',None)
    row.pop('flight3d')
    return row


def restore_and_check(frames):
    base=[original(f) for f in frames]
    assert not any('deflection_fit' in f or f.get('flight3d',{}).get('deflection') for f in base)
    valid=set(windows(base))
    replay=base.copy()
    for a,f in enumerate(frames):
        if 'deflection_fit' not in f:continue
        b,data,_=f['deflection_fit']
        assert (a,b) in valid and not any('deflection_prior' in r for r in replay[a:b])
        result=solve(base,a,b,data)
        assert result
        apply(replay,a,b,data,result)
    assert replay==frames
    return base
