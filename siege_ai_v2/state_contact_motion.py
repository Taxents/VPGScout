"""Short camera-supported ball paths through contacts in an uninterrupted shot."""
import numpy as np
from .state_geometry import subpose,METRES,ORIGIN


def project(rows,cams,fs,a,b):
    peaks=[]
    for i in range(5*a+3,5*b+2):
        t=i//5
        cam=subpose(cams,fs,t,i%5-2)
        if cam is None or cam.sigma>1.55:return
        peak=[]
        for x,y,q in rows[i][1]:
            if q<.55 or not (15<x<945 and 28<y<513):continue
            xy=cam.ground([x,y])
            if np.all(xy>=-1) and np.all(xy<=[106,69]):
                peak.append([*xy.round(4).tolist(),float(q)])
        peaks.append(peak)
    return peaks


def fit(left,right,peaks):
    """Fixed endpoints with one robust observation per frame and a curvature cost."""
    n=len(peaks)+1
    if n not in (5,10,15,20):return
    xy=(np.asarray([left[:2],right[:2]])-ORIGIN)*METRES
    if np.linalg.norm(xy[1]-xy[0])>n*.98:return
    line=np.linspace(*xy,n+1)
    target=line.copy()
    weights=np.zeros(n+1)
    for i,group in enumerate(peaks,1):
        choices=[]
        for x,y,q in group:
            if not .55<=q<=1:continue
            d=np.linalg.norm(line[i]-[x,y])
            if d<=min(2.,.65+.55*min(i,n-i)):
                choices.append((d+1.6*(1-q),x,y,q))
        choices.sort()
        if not choices:continue
        if len(choices)>1 and choices[1][0]-choices[0][0]<.24:continue
        _,x,y,q=choices[0]
        target[i]=[x,y]
        weights[i]=q**2
    strong=np.flatnonzero(weights>=.78**2)
    if len(strong)<max(3,.35*n) or np.diff(np.r_[0,strong,n]).max()>9:return
    if n>=15 and (strong[0]>4 or n-strong[-1]>4):return
    if np.linalg.norm(np.diff(target[strong],axis=0),axis=1).max(initial=0)>6:return
    D=np.diff(np.eye(n+1),2,axis=0)[:,1:-1]
    w=weights[1:-1]
    offset=np.linalg.solve(np.diag(w+.07)+4*D.T@D,w[:,None]*(target-line)[1:-1])
    path=line.copy()
    path[1:-1]+=offset
    if np.linalg.norm(path[strong]-target[strong],axis=1).max()>.87:return
    if np.linalg.norm(np.diff(path,axis=0),axis=1).max()>1.45:return
    if np.linalg.norm(np.diff(path,2,axis=0),axis=1).max()>.46:return
    return (path/METRES+ORIGIN).round(3).tolist()


def recover(fs,rows,cams,stats):
    a=None
    for b,f in enumerate(fs):
        if not f['live'] or f['cut']:a=None
        if not f['live'] or f['ball'][2]==7:continue
        if a is not None and b-a<=4 and (b-a>1 or fs[a].get('stop') or f.get('stop')):
            restore(fs,rows,cams,a,b,stats)
        a=b


def restore(fs,rows,cams,a,b,stats):
    window=fs[a:b+1]
    if any(v.get('flight3d') or v.get('kick_view') or v.get('fade') or v.get('restart')
           or v.get('air_projection') or v.get('landing_cue') for v in window):return
    if any(v.get('camera_mode') not in ('wide','restart') for v in window):return
    if any(v['ball'][2] not in (1,3,4,6) for v in (fs[a],fs[b])):return
    if any('22' in v.get('reconstruction',{}) for v in window[1:-1]):return
    peaks=project(rows,cams,fs,a,b)
    if not peaks:return
    path=fit(fs[a]['ball'],fs[b]['ball'],peaks)
    if not path:return
    fs[a]['contact_fit']=dict(end=b,peaks=peaks)
    for t in range(a,b):
        f=fs[t]
        i=(t-a)*5
        f['contact_motion']=a
        f['motion30']=[r for r in f.get('motion30',[]) if r[0]!=22]+[[22,path[i+1:i+5]]]
        if t>a:
            f.setdefault('reconstruction',{})['22']=dict(method='contact_motion',previous=f['ball'],
                                                         anchors=[[a,22],[b,22]])
            f['ball']=[*path[i],6]
            f['supports']['ball']=[a,b]
            stats['contact_gaps']+=1
        stats['contact_intervals']+=1


def verify(fs,a):
    proof=fs[a]['contact_fit']
    b=proof['end']
    assert 1<=b-a<=4 and len(proof['peaks'])==5*(b-a)-1
    assert all(f['live'] and not f.get('flight3d') for f in fs[a:b+1])
    assert not any(v['cut'] for v in fs[a+1:b+1])
    assert all(fs[t]['ball'][2] in (1,3,4,6) for t in (a,b))
    path=fit(fs[a]['ball'],fs[b]['ball'],proof['peaks'])
    assert path
    for t in range(a,b):
        i=5*(t-a)
        assert fs[t]['contact_motion']==a
        assert [p for j,p in fs[t]['motion30'] if j==22]==[path[i+1:i+5]]
        if t>a:
            assert fs[t]['ball']==[*path[i],6]
            assert fs[t]['reconstruction']['22']['previous'][2]==7
            assert fs[t]['supports']['ball']==[a,b]
