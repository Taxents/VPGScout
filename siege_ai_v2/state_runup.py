"""Locate an off-field restart taker relative to the stationary ball in two views."""
import numpy as np
from .state_geometry import Pose, METRES
from .replay_motion import distance


def candidate(f):
    if not f['live'] or f.get('stop') or f.get('flight3d') or f.get('goal_region'):return
    x,y,q=f['ball']
    if q!=1 or min(abs(x-14),abs(x-208))>2 or not 11<abs(y-64)<33:return
    if f.get('control')!='unknown':return
    missing=[(key,j) for key in ('team','other') for j,p in enumerate(f[key]) if p[3]==7]
    if len(missing)!=1:return
    key,j=missing[0]
    if any(k==j+(11 if key=='other' else 0) for k,_ in f.get('motion30',[])):return
    if sum(p[3] in (1,3,4) for p in f[key])<8:return
    opposite=f['other' if key=='team' else 'team']
    # The other team must have its own isolated deep player across the pitch.
    goal=[14 if x>111 else 208,64]
    if sum(p[3] in (1,3,4) and distance(p[1:3],goal)<18 for p in opposite)!=1:return
    if any(distance(p[1:3],goal)<24 for p in f[key] if p[3]!=7):return
    if any(distance(p[1:3],f['ball'])<4 for side in ('team','other') for p in f[side] if p[3]!=7):return
    return key,j


def windows(fs):
    a=0
    while a<len(fs):
        pick=candidate(fs[a])
        if not pick or not fs[a]['cut']:
            a+=1
            continue
        b=a+1
        while b<len(fs):
            current=candidate(fs[b])
            if (not current or current[0]!=pick[0] or distance(fs[b]['ball'],fs[a]['ball'])>1.3
                    or not fs[b]['cut'] and current!=candidate(fs[b-1])):break
            b+=1
        # A partial shot would introduce a jump at the first uncorrected guide.
        if b-a>=3 and (b==len(fs) or fs[b]['cut'] or not fs[b]['live']):yield a,b
        a=b


def collect(rows,peer,model,sensors,a,b):
    def view(source,m,kit):
        scans=[]
        for i in range(a,b):
            peaks=source[5*i+2][1]
            bodies=source[5*i+2-i%2][3]
            scans.append([peaks[:1],[p for p in (bodies or []) if p[3]>=.5 and p[2]>=35]])
        return [m['lens'],m['ratio'],kit,scans]
    other=sensors['opponent']
    return [view(rows,model,sensors['kit']),view(peer,other['lens'],other['kit'])]


def offset(view,n):
    lens,ratio,kit,scans=view
    if not (.0001<lens<.003 and .2<ratio<.85 and len(scans)==n):return
    colours=np.asarray(kit,float)
    if colours.shape!=(2,3) or not np.isfinite(colours).all():return
    pairs=[]
    for peaks,bodies in scans:
        if len(peaks)!=1:return
        x,y,q=peaks[0]
        if not (20<x<940 and 60<y<430 and .9<=q<=1):return
        options=[]
        for u,v,h,confidence,*rgb in bodies:
            if not (20<u<940 and 70<v<450 and 35<=h<=90 and .53<=confidence<=1):continue
            if min(np.linalg.norm(colours-rgb,axis=1))<55:continue
            if not .65*h<abs(u-x)<2.4*h or abs(v-y)>h:continue
            options.append([u,v,h,*rgb])
        if len(options)!=1:return
        pairs.append([x,y,*options[0]])
    arr=np.array(pairs,float)
    if not np.isfinite(arr).all() or np.ptp(arr[:,:5],axis=0).max()>4:return
    x,y,u,v,h,*rgb=np.median(arr,axis=0)
    # Pinhole scale is inferred from the apparent height of a standing
    # player. The pitch translation cancels in a foot-to-ball difference.
    lo,hi=.04,.15
    for _ in range(18):
        cam=Pose(np.zeros(2),(lo+hi)/2,lens,ratio,1.)
        foot=cam.ground([u,v])
        if v-cam.project(np.r_[foot,1.83])[1]>h:lo=cam.scale
        else:hi=cam.scale
    if not .045<cam.scale<.14:return
    return foot-cam.at_height([x,y],.11),np.array(rgb)


def solve(fs,a,b,data):
    if len(data)!=2:return
    views=[offset(view,b-a) for view in data]
    if any(v is None for v in views):return
    (p,c),(q,d)=views
    if np.linalg.norm(p-q)>.8 or np.linalg.norm(c-d)>85:return
    centre=np.median([f['ball'][:2] for f in fs[a:b]],axis=0)
    pos=centre+(p+q)/2/METRES
    outside=(pos[0]-208 if centre[0]>111 else 14-pos[0])*METRES[0]
    if not .35<outside<3 or not 1.5<np.linalg.norm((p+q)/2)<5:return
    if not 10<=pos[1]<=118:return
    return pos.round(3).tolist()


def apply(fs,a,b,data,pos):
    for i in range(a,b):
        f=fs[i]
        key,j=candidate(f)
        old=f[key][j]
        players=f[key].copy()
        players[j]=[old[0],*pos,6,old[4]]
        supports=dict(f['supports'])
        supports[key]={**supports[key],str(old[0]):[a,b-1]}
        fs[i]=dict(f,runup_prior=[key,j,old,f['supports']],supports=supports,**{key:players})
    fs[a]['runup_fit']=[b,data]


def recover(fs,rows,peer,model,sensors,stats):
    if peer is None or not sensors.get('kit') or not sensors.get('opponent',{}).get('kit'):return
    for a,b in list(windows(fs)):
        data=collect(rows,peer,model,sensors,a,b)
        pos=solve(fs,a,b,data)
        if pos:
            apply(fs,a,b,data,pos)
            stats['runup_estimates']+=b-a


def original(f):
    if 'runup_prior' not in f:return f
    row=f.copy()
    key,j,p,supports=row.pop('runup_prior')
    row.pop('runup_fit',None)
    row[key]=row[key].copy()
    row[key][j]=p
    row['supports']=supports
    return row


def restore_and_check(frames):
    base=[original(f) for f in frames]
    assert not any('runup_fit' in f for f in base)
    valid=set(windows(base))
    replay=base.copy()
    for a,f in enumerate(frames):
        if 'runup_fit' not in f:continue
        b,data=f['runup_fit']
        assert (a,b) in valid
        pos=solve(base,a,b,data)
        assert pos
        apply(replay,a,b,data,pos)
    assert replay==frames
    return base
