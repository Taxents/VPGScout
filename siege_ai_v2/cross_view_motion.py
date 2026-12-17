"""Camera positions from the opposite team's anonymous HUD pattern. Replay only."""
from collections import Counter,defaultdict
import numpy as np
from .anonymous_projection import calibrate,rectify
from .replay_motion import distance,between


def project_marks(tr,detail,rows,*,body_paths=None,ball_views=None):
    """Fit opponent constellations. Check interpolated transforms against other colours."""
    frames=tr['frames']
    if (len(rows)!=2*len(frames) or tr['fps']!=6 or detail['fps']!=6 or tr['start']!=detail['offset']
        or len(detail['live'])!=len(frames) or len(detail['feet'])!=len(frames)):
        raise ValueError('Different camera timeline')
    ours=('HOME','AWAY')[tr['side']]
    other=('AWAY','HOME')[tr['side']]
    marks=defaultdict(list)
    unique=Counter(s.get('symbol') for s in tr['slots'])
    for i,side,k,q,x,y,h,u,v in detail['body_marks']:
        if side==ours and q>=.65 and unique[k]==1:
            marks[i].append((k,q,x,y,u,v))
    projections=defaultdict(dict)
    counts=Counter()
    fits={}
    for i,feet in enumerate(detail['feet']):
        if not detail['live'][i]:continue
        rivals=np.array([[x,y] for x,y,h,s in feet if s==other],float).reshape(-1,2)
        r=rows[2*i+1]
        dots=r[r[:,3]>=180,:2].astype(float)
        fit=calibrate(rivals,dots)
        if fit and fit['mean']<=1.45:fits[i]=fit
    counts['calibrated']=len(fits)
    cuts=set(detail['cuts'])
    keys_sorted=sorted(fits)
    for a,b in zip(keys_sorted,keys_sorted[1:]):
        if not 1<b-a<=15 or any(i in cuts or not detail['live'][i] for i in range(a+1,b+1)):continue
        start,end=fits[a],fits[b]
        if abs(start['scale']-end['scale'])>.009:continue
        if distance(start['origin'],end['origin'])>3.5*(b-a):continue
        steady=False
        if a-1 in fits and b+1 in fits and a not in cuts and b+1 not in cuts and not fits[a-1].get('estimated'):
            v=(np.array(end['origin'])-start['origin'])/(b-a)
            prior=np.array(start['origin'])-fits[a-1]['origin']
            future=np.array(fits[b+1]['origin'])-end['origin']
            steady=b-a<=8 and max(distance(v,prior),distance(v,future))<.85
        for i in range(a+1,b):
            ratio=(i-a)/(b-a)
            fits[i]=dict(lens=start['lens'],ratio=start['ratio'],
                         scale=start['scale']*(1-ratio)+end['scale']*ratio,
                         origin=between(start['origin'],end['origin'],ratio),
                         anchors=start['anchors']+end['anchors'],estimated=True,steady=steady)
    for i,fit in fits.items():
        readings=marks.get(i,[])
        feet=detail['feet'][i]
        if body_paths is not None and not fit.get('estimated'):
            # Retain only unidentified same-kit bodies for short gaps in colour readings.
            tagged={(x,y) for _,_,x,y,*_ in readings}
            free=np.array([[x,y] for x,y,h,s in feet if s==ours and (x,y) not in tagged],float).reshape(-1,2)
            unmarked=rectify(free,fit['lens'],fit['ratio'])*fit['scale']+fit['origin']
            body_paths[i]=[p.tolist() for p in unmarked if 13<=p[0]<=210 and 10<=p[1]<=118
                           and min(distance(p,a) for a in fit['anchors'])<24]
        if ball_views is not None and not fit.get('estimated') and detail['ball'][i]:
            ball=detail['ball'][i]
            xy=rectify(np.array([ball[:2]],float),fit['lens'],fit['ratio'])[0]*fit['scale']+fit['origin']
            if 13<=xy[0]<=210 and 10<=xy[1]<=118 and min(distance(xy,a) for a in fit['anchors'])<24:
                ball_views[i]=xy.tolist()
        if not readings:continue
        keys=Counter(k for k,*_ in readings)
        pixels=Counter((u,v) for *_,u,v in readings)
        locations=Counter((x,y) for x,y,h,s in feet if s==ours)
        plane=rectify(np.array([[x,y] for _,_,x,y,*_ in readings]),fit['lens'],fit['ratio'])
        projected=plane*fit['scale']+fit['origin']
        checks={}
        if fit.get('estimated'):
            others={k:(x,y) for k,x,y,_,q in frames[i]['team'] if q>=.82}
            for (k,q,x,y,u,v),p in zip(readings,projected,strict=True):
                if k in others and keys[k]==1 and pixels[u,v]==1 and q>=.75 and locations[x,y]==1:
                    checks[k]=distance(p,others[k])
        for (k,q,x,y,u,v),p in zip(readings,projected,strict=True):
            if keys[k]!=1 or pixels[u,v]!=1 or locations[x,y]!=1:continue
            if not (13<=p[0]<=210 and 10<=p[1]<=118):continue
            if min(distance(p,a) for a in fit['anchors'])>24:continue
            if fit.get('estimated'):
                residuals=[v for j,v in checks.items() if j!=k]
                if not residuals:continue
                if sum(v<1.6 for v in residuals)<2 and not (fit['steady'] and min(residuals)<1.1):continue
                if np.median(residuals)>1.3:continue
                q=min(q,.8)
                counts['pan_checked']+=1
            projections[k][i]=[round(float(p[0]),2),round(float(p[1]),2),q]
            counts['projected']+=1
    return projections,counts


def separate(tr,projections,blocked):
    """Do not claim a teammate's observed position, even when colours are similar."""
    confirmed=defaultdict(dict)
    for k,path in projections.items():
        for i,p in path.items():
            if (i,k) in blocked:continue
            if any(key!=k and distance(p,(x,y))<1.6 for key,x,y,*_ in tr['frames'][i]['team']):continue
            confirmed[k][i]=p
    return confirmed


def bridge(a,b,left,right,path,fps=6):
    """Select a supported path through the gap. A skip needs anchors on both sides."""
    from .trajectory import search
    if not 3<=b-a<=12*fps or min(left[4],right[4])<.65:return
    if distance(left[1:3],right[1:3])>1.1+12*(b-a)/fps:return
    pool={i:[(i,*path[i])] for i in range(a+1,b) if i in path}
    if len(pool)<max(2,.55*(b-a-1)):return
    chain=search((a,*left[1:3],left[4]),(b,*right[1:3],right[4]),pool,fps,limit=.68)
    if not chain:return
    witnesses=chain[1:-1]
    if len(witnesses)<max(2,.55*(b-a-1)):return
    if sum(p[3]>=.75 for p in witnesses)<max(2,.35*(b-a-1)):return
    samples=[]
    for p,q in zip(chain,chain[1:]):
        if q[0]-p[0]>3: return
        for t in range(p[0]+1,min(b,q[0]+1)):
            xy=between(p[1:3],q[1:3],(t-p[0])/(q[0]-p[0]))
            # A disagreeing high-quality body reading may mean a different player.
            if t in path and path[t][2]>=.8 and distance(path[t],xy)>2.5:return
            samples.append((t,xy))
    return samples,[p[0] for p in witnesses]


def candidates(tr,detail,motion,projections,blocked):
    bounds=set(motion['boundaries'])|set(detail['cuts'])
    paths=defaultdict(list)
    attempts=[]
    for i,f in enumerate(tr['frames']):
        for p in f['team']:paths[p[0]].append((i,p))
    for k,points in paths.items():
        for (a,left),(b,right) in zip(points,points[1:]):
            if not 3<=b-a<=72:continue
            if any((i,k) in blocked or not detail['live'][i] or (i>a and i in bounds) or
                   any(p['symbol']==k for p in motion.get('marker_conflicts',{}).get(i,[]))
                   for i in range(a,b+1)):continue
            if any(any(p[0]==k for p in motion['fills'].get(i,{}).get('team',[])) for i in range(a+1,b)):continue
            result=bridge(a,b,left,right,projections.get(k,{}))
            if not result:continue
            samples,ticks=result
            # Unlabelled camera bodies cannot themselves establish a change of identity.
            marked=[i for i in ticks if projections[k][i][2]>=.65]
            if left[3]!=right[3] and (len(marked)<3 or marked[0]-a>4 or b-marked[-1]>4):continue
            attempts.append(dict(symbol=k,left=a,right=b,segment=left[3],end_segment=right[3],
                ticks=ticks,marked=marked,hz=6,samples=samples,method='camera marker path'))
    return attempts


def body_links(tr,detail,confirmed,body_paths,blocked):
    """Match unlabelled bodies only between strong overhead readings of one colour."""
    cuts=set(detail['cuts'])
    out=defaultdict(dict)
    proposals=defaultdict(list)
    for k,path in confirmed.items():
        out[k]=dict(path)
        keys=sorted(path)
        for a,b in zip(keys,keys[1:]):
            if not 2<=b-a<=6 or min(path[a][2],path[b][2])<.75:continue
            if any(not detail['live'][t] or t in cuts or (t,k) in blocked for t in range(a+1,b+1)):continue
            if distance(path[a],path[b])>1.1+2*(b-a):continue
            for t in range(a+1,b):
                xy=between(path[a][:2],path[b][:2],(t-a)/(b-a))
                near=sorted((distance(p,xy),p) for p in body_paths.get(t,[]))
                if not near or near[0][0]>1.45 or (len(near)>1 and near[1][0]<near[0][0]+1.5):continue
                p=near[0][1]
                if any(other!=k and distance(p,(x,y))<1.8 for other,x,y,*_ in tr['frames'][t]['team']):continue
                proposals[t].append((k,p))
    for t,entries in proposals.items():
        for k,p in entries:
            if any(j!=k and distance(p,q)<1.8 for j,q in entries):continue
            out[k][t]=[round(p[0],2),round(p[1],2),.55]
    return out



def add_camera(data,detail,rows,layer,blocked,*,camera_marks=None,temporal=None):
    from .trajectory import merge
    tr=data['tracking']
    if (layer.get('analysis_eligible') is not False or layer.get('track_key')!=data['track_key']
        or not data['track_key'] or detail['match_id']!=data['match_id']
        or detail['model']!=data['camera']['model'] or 'camera_windows' in layer):
        raise ValueError('Unbound camera evidence')
    bodies={}
    ball_views={} if detail.get('ball') else None
    projections,counts=project_marks(tr,detail,rows,body_paths=bodies,ball_views=ball_views)
    if ball_views:
        from .paired_ball import supplement
        supplement(data,detail,rows,ball_views,layer)
        if temporal is not None:
            from .flight_radar import supplement as flight
            flight(data,detail,rows,temporal,ball_views,layer)
    confirmed=separate(tr,projections,blocked)
    if camera_marks is not None:camera_marks.update(confirmed)
    paths=body_links(tr,detail,confirmed,bodies,blocked)
    # For paths already recovered from radar, compare the two estimates without
    # feeding any interpolated positions into the camera fit.
    for span in layer['spans']:
        if span.get('method')!='paired radar':continue
        k,seg=span['key']
        a,b=span['left'],span['right']
        if b-a<4:continue
        path=paths.get(k,{})
        checks=[]
        for i in range(a+1,b):
            p=path.get(i)
            if not p or p[2]<.65:continue
            row=layer['fills'].get(i,{}).get('team',[])
            dot=next((x for x in row if x[0]==k and x[3]==seg),None)
            if dot:checks.append((i,distance(dot[1:3],p)))
        if (len(checks)>=max(3,.6*(b-a-1)) and checks[0][0]-a<=4 and b-checks[-1][0]<=4
                and max(v for _,v in checks)<2.5 and np.median([v for _,v in checks])<1.1):
            span['camera_match']=[i for i,_ in checks]
    offered=candidates(tr,detail,layer,paths,blocked)
    kept=merge(tr,layer,offered)
    layer['camera_windows']=len(kept)
    return kept

