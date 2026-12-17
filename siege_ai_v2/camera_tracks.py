"""Short tracks in image coordinates, using FC Clubs overhead colour markers."""
from collections import Counter, defaultdict
from math import ceil, dist
from statistics import median


def tracks(detail,tr,cuts):
    """Keep distinct sightings. Never propagate an identity across a shot or fill missing samples."""
    if not tr or tr.get('opening_mode')=='triangles' or not detail.get('body_marks'):return []
    team=('HOME','AWAY')[tr['side']]
    fps=tr['fps']
    unique=Counter(s.get('symbol') for s in tr['slots'])
    frames=tr['frames']
    if fps!=detail['fps'] or tr['start']!=detail['offset'] or len(frames)!=len(detail['contacts']):
        raise ValueError('Body timeline mismatch')
    rows=defaultdict(list)
    for i,side,k,q,x,y,h,u,v in detail['body_marks']:
        if not 0<=i<len(frames):raise ValueError('Unexpected body sample')
        if side==team and unique[k]==1 and q>=.65:
            rows[i].append((k,x,y,h,q,u,v))
    groups=[]
    active={}
    last={}
    cuts=set(cuts)|set(detail.get('cuts',()))
    opening=round((tr.get('opening_s',tr['start'])-tr['start'])*fps)
    for i,ok in enumerate(detail['live']):
        if i<opening:continue
        if i in cuts or not ok:active.clear();last={}
        if not ok:continue
        row=rows.get(i,())
        counts=Counter(p[0] for p in row)
        peaks=Counter(p[-2:] for p in row)
        now={}
        for k,x,y,h,q,u,v in row:
            if counts[k]!=1 or peaks[u,v]!=1:
                active.pop(k,None)
                continue
            now[k]=(x,y,h,q)
        shared=last.keys()&now.keys()
        # Subtract a robust estimate of camera pan only when several colours agree.
        drift=[median(now[k][d]-last[k][d] for k in shared) if len(shared)>=4 else 0 for d in (0,1)]
        for k,(x,y,h,q) in now.items():
            track=active.get(k)
            if track:
                j,a,b,r,*_=track['reads'][-1]
                dt=(i-j)/fps
                correction=drift if j+1==i else (0,0)
                if (dt>.36 or max(r,h)>1.55*min(r,h) or
                        dist((x-a,y-b),correction)>max(h,r)*(.56+dt*4.5)):
                    track=None
            if not track:
                track=dict(symbol=k,reads=[],contacts=[])
                active[k]=track
                groups.append(track)
            track['reads'].append([i,x,y,h,q])
            if detail['contacts'][i]==team and detail['contact_points'][i]==[x,y,h]:
                track['contacts'].append(i)
        last=now
    out=[]
    for group in groups:
        reads=group['reads']
        if len(reads)<max(3,ceil(.45*fps)) or sum(r[-1]>=.75 for r in reads)<2:continue
        group.update(segment=len(out)+1,first=reads[0][0],last=reads[-1][0])
        out.append(group)
    return out


def disputed(paths,tr):
    """Stop using a radar identity between its last and next independent position checks.

    A separation of 24 radar pixels is over a tenth of the pitch length. Smaller
    disagreements can arise from perspective at the edge of the camera.
    """
    conflicts=defaultdict(list)
    agreement=defaultdict(list)
    for path in paths:
        for i,seg,error in path.get('conflicts',[]):
            if error>=24:conflicts[path['symbol'],seg].append(i)
        for i,seg,error in path.get('agreements',[]):
            agreement[path['symbol'],seg].append(i)
    if not conflicts:return []
    times=defaultdict(list)
    for i,frame in enumerate(tr['frames']):
        for k,x,y,seg,q in frame['team']:
            if (k,seg) in conflicts:times[k,seg].append(i)
    out={}
    for key,hits in conflicts.items():
        k,seg=key
        samples=times[key]
        for i in hits:
            if i not in samples:raise ValueError('Disagreement outside track')
            a=max([j+1 for j in agreement[key] if j<i]+[samples[0]])
            b=min([j-1 for j in agreement[key] if j>i]+[samples[-1]])
            out.setdefault((k,seg,a,b),dict(symbol=k,segment=seg,first=a,last=b,conflicts=[]))['conflicts'].append(i)
    return sorted(out.values(),key=lambda x:x['first'])


def attach(data,detail,cuts):
    values=tracks(detail,data.get('tracking'),cuts)
    if values:corroborate(values,data['tracking'])
    data['camera_tracks']=values
    held=disputed(values,data.get('tracking'))
    if held:data['disputed_tracks']=held
    else:data.pop('disputed_tracks',None)
    data['summary']['disputed_intervals']=len(held)
    from .kickoff_proof import verify
    checks=verify(data.get('tracking'),values,detail,cuts)
    if checks:data['kickoff_checks']=checks
    else:data.pop('kickoff_checks',None)
    data['summary']['kickoff_checks']=len(checks)
    data['summary']['cross_view_agreements']=sum(len(p['agreements']) for p in values)
    data['summary']['cross_view_conflicts']=sum(len(p['conflicts']) for p in values)
    data['summary'].update(camera_tracks=len(values),camera_reads=sum(len(v['reads']) for v in values))


def corroborate(paths,tr):
    """Leave the tested colour out. Calibrate only upright, standard broadcast views.

    An independent agreement check in radar pixels, never a new tracked position.
    """
    shared=defaultdict(list)
    for p in paths:
        p['agreements']=[]
        p['conflicts']=[]
        k=p['symbol']
        for i,x,y,h,q in p['reads']:
            dots=[v for v in tr['frames'][i]['team'] if v[0]==k and v[4]>=.82]
            if len(dots)==1:
                _,u,v,segment,_=dots[0]
                shared[i].append((x,y,u,v,p,segment))
    for i,points in shared.items():
        if len(points)<5:continue
        for j,(x,y,u,v,path,seg) in enumerate(points):
            anchors=points[:j]+points[j+1:]
            def axis(d,min_gap):
                slopes=[(a[d+2]-b[d+2])/(a[d]-b[d]) for n,a in enumerate(anchors)
                        for b in anchors[:n] if abs(a[d]-b[d])>=min_gap]
                if len(slopes)<2:return None
                scale=median(slopes)
                if not .035<scale<.38:return None
                return scale,median(p[d+2]-scale*p[d] for p in anchors)
            hx=axis(0,100)
            hy=axis(1,55)
            if not hx or not hy:continue
            def error(a,b,c,d):
                return dist((a*hx[0]+hx[1],b*hy[0]+hy[1]),(c,d))
            residuals=[error(*p[:4]) for p in anchors]
            if median(residuals)>3 or max(residuals)>7:continue
            if (x<min(p[0] for p in anchors)-180 or x>max(p[0] for p in anchors)+180
                or y<min(p[1] for p in anchors)-100 or y>max(p[1] for p in anchors)+100):continue
            delta=error(x,y,u,v)
            if delta<=5:path['agreements'].append([i,seg,round(delta,2)])
            elif delta>=14:path['conflicts'].append([i,seg,round(delta,2)])
    for path in paths:
        path['agreements'].sort()
        path['conflicts'].sort()
        support=Counter(seg for _,seg,_ in path['agreements'])
        path['checked']=bool(not path['conflicts'] and len(support)==1 and max(support.values())>=2)

