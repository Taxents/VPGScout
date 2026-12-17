"""Small screen-space observations. No inferred identity or contact."""
import cv2
import numpy as np
from .anonymous_projection import rectify
from .replay_motion import distance,between


def corner_view(frame):
    """Recognize the close set-piece camera from the aiming ray and flag.

    At 960x540 the cyan aiming ray runs down the centre to a stationary
    ball, next to a flagpole meeting the foreground touchline.
    """
    strip=frame[220:420,469:492].astype(np.int16)
    b,g,r=cv2.split(strip)
    if ((b-r>38)&(g-r>30)&(b>118)).sum(axis=0).max()<38:return []
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    choices=[]
    for sign in (-1,1):
        x=480+sign*86
        patch=gray[310:475,x-32:x+32].astype(np.int16)
        contrast=patch[:,4:-4]-np.maximum(patch[:,:-8],patch[:,8:])
        if (contrast>28).sum(axis=0).max()<60:continue
        floor=gray[415:498,310:650]
        lines=cv2.HoughLinesP(cv2.Canny(floor,40,90),1,np.pi/180,40,minLineLength=96,maxLineGap=14)
        if lines is None:continue
        if not any(abs(x1-x0)>95 and 0<=sign*(y1-y0)/(x1-x0)<.24 and
                   44<y0+(x-310-x0)*(y1-y0)/(x1-x0)<72
                   for x0,y0,x1,y1 in lines.reshape(-1,4)):continue
        choices.append(['corner',sign,0,0,0,0])
    return choices if len(choices)==1 else []


def cues(frame):
    if frame.shape[:2]!=(540,960):
        frame=cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA)
    crop=frame[35:500,22:938]
    hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)
    out=corner_view(frame)
    for kind,lo,hi in [('cross',(20,90,190),(39,255,255)),
                       ('orange',(4,165,155),(20,255,255)),
                       ('lime',(38,135,150),(86,255,255)),
                       ('yellow',(20,78,164),(38,255,255))]:
        mask=cv2.inRange(hsv,lo,hi)
        if kind!='cross':
            mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((4,3),np.uint8))
        _,_,boxes,_=cv2.connectedComponentsWithStats(mask,8)
        for x,y,w,h,area in boxes[1:].tolist():
            if kind=='cross':
                if not (6<=w<=20 and 2<=h<=10 and w>=1.35*h and 9<=area<=85):continue
                patch=mask[y:y+h,x:x+w]>0
                if patch.sum(1).max()<.66*w or patch.sum(0).max()<.65*h:continue
            elif not (4<=w<=29 and 7<=h<=38 and area>=35 and .24<=w/h<=1.65):continue
            out.append([kind,x+22+w/2,y+35+h/2,w,h,area])
    return out




def tracks(frames,model,raw,lo,hi):
    """Link the same screen cue in pitch coordinates despite camera pan."""
    paths=[]
    active=[]
    for t in range(lo,hi):
        fit=frames[t].get('transform')
        if not fit:continue
        scale,origin,*_=fit
        active=[p for p in active if t-p[-1][0]<=(4 if p[0][1]=='cross' else 11)]
        for kind,x,y,w,h,area in raw.get(t,()):
            if y<65 or y>475 or x<42 or x>918:continue
            if kind=='cross':
                if w<7 or h>8 or w/h<1.6 or area>60:continue
                foot=y
            else:
                if h<13 or w/h>1 or area<55 or 385<x<575 and y>414:continue
                foot=y+1.48*h
            p=rectify(np.array([[x,foot]]),model['lens'],model['ratio'])[0]*scale+origin
            if not (11<=p[0]<=211 and 7<=p[1]<=120):continue
            p=p.round(3).tolist()
            if kind!='cross' and min(distance(p,(g,64)) for g in (14,208))>13:continue
            opts=[]
            for j,path in enumerate(active):
                u,k,q,*_=path[-1]
                if u==t or k!=kind:continue
                d=distance(p,q)
                if kind=='cross':
                    if d>1.8 or distance(p,path[0][2])>2.6:continue
                elif d>min(8,1.5*(t-u)+.7):continue
                opts.append((d+.2*(t-u),j))
            if opts:path=active[min(opts)[1]]
            else:
                path=[]
                paths.append(path)
                active.append(path)
            path.append((t,kind,p,x,y))
    for path in paths:
        if len(path)<4:continue
        a,b=path[0][0],path[-1][0]
        if len(path)<.4*(b-a+1):continue
        if max(x for *_,x,y in path)-min(x for *_,x,y in path)<9:continue
        yield path


def clean_run(path):
    """Select a maximum-support keeper trajectory in a goal area."""
    scores=[]
    for i,(t,k,p,*_) in enumerate(path):
        best=(0,[])
        for j in range(i):
            u,_,q,*_=path[j]
            if t<=u or t-u>11:continue
            d=distance(p,q)
            if d>1.55*(t-u)+.45:continue
            value,idx=scores[j]
            if value-.18*d>best[0]:best=value-.18*d,idx
        scores.append((best[0]+1,best[1]+[i]))
    return {path[i][0]:path[i][2] for i in max(scores)[1]}


def segment(nodes):
    ts=sorted(nodes)
    out=dict(nodes)
    for a,b in zip(ts,ts[1:]):
        for t in range(a+1,b):
            out[t]=between(nodes[a],nodes[b],(t-a)/(b-a))
    return out


def keeper_slot(frames,lo,hi,run,a0,b0):
    """Both shoulders must place the same anonymous slot near this goal."""
    a,b=min(run),max(run)
    options=[]
    for key in ('team','other'):
        for j in range(11):
            def row(t):return frames[t][key][j]
            l=next((t for t in range(a0,max(lo-1,a-13),-1) if row(t)[3] in (1,3,4)),None)
            r=next((t for t in range(min(b,b0),min(b+13,hi)) if row(t)[3] in (1,3,4)),None)
            if l is None or r is None:continue
            if max(distance(run.get(l,run[a]),row(l)[1:3]),distance(run[b],row(r)[1:3]))>8:continue
            if any(row(t)[3] in (1,3) for t in range(l+1,r)):continue
            displaced=[t for t in range(l+1,r) if row(t)[3]==4]
            if len(displaced)>5 or any(t not in run or distance(run[t],row(t)[1:3])<15
                                      for t in displaced):continue
            if displaced and (len(run)<20 or r-l<35):continue
            nodes={t:p for t,p in run.items() if l<t<r}
            nodes.update({l:row(l)[1:3],r:row(r)[1:3]})
            if len(nodes)<10:continue
            track=segment(nodes)
            if any(distance(track[t],track[t-1])>2.45 for t in range(l+1,r+1)):continue
            if any(distance(track[t],p[1:3])<.6 for t in track
                   for k,p in enumerate(frames[t][key]) if k!=j and p[3] in (1,3,4)):continue
            options.append((key,j,l,r,nodes,track))
    if len(options)==1:return options[0]


def keeper_recovery(frames,lo,hi,paths,stats):
    # A sequence of nearby ball readings before the HUD fades establishes
    # a candidate hold. The colour of a shirt alone cannot establish one.
    for a in range(lo,hi):
        if not frames[a]['ball'] or frames[a]['ball'][2]!=1:continue
        if a+10>=hi or any(frames[i]['ball'][2]==1 for i in range(a+1,a+5)):continue
        point=frames[a]['ball'][:2]
        if min(distance(point,(g,64)) for g in (14,208))>8:continue
        b=next((i for i in range(a+1,min(hi,a+61))
                if frames[i]['ball'][2] in (1,3,4) and i+1<hi and
                frames[i+1]['ball'][2] in (1,3,4)),None)
        if b is None or b-a<12 or not any(frames[t]['ball'][2]==7 for t in range(a+1,b)):continue
        candidates=[]
        for kind in set(p[0][1] for p in paths if p[0][1]!='cross'):
            readings=sorted(u for path in paths if path[0][1]==kind for u in path
                            if a-14<=u[0]<=b+3 and distance(u[2],point)<11)
            if len(readings)<9:continue
            run=clean_run(readings)
            if sum(t in run and frames[t]['ball'][2]==1 and distance(run[t],frames[t]['ball'])<2.8
                   for t in range(max(a-9,lo),a+1))<4:continue
            if max(run)<a+7:continue
            candidates.append((kind,run))
        if len(candidates)!=1:continue
        kind,run=candidates[0]
        slot=keeper_slot(frames,lo,hi,run,a,b)
        if not slot:continue
        key,j,l,r,nodes,track=slot
        # The end of a hold is bounded by the time required to reach the
        # next usable ball reading. Reject incompatible isolated HUD blips
        # only when the goalkeeper is still observed on both sides.
        release=min(b-2,max(t for t in run if t<b))
        while release>a+5 and distance(track[release],frames[b]['ball'])>5.4*(b-release):
            release-=1
        if release<=a+5 or b-release>18:continue
        if distance(track[a+1],point)>4:continue
        if any(frames[t]['ball'][2] in (1,3,4) and
               (t>release or t not in run or distance(run[t],frames[t]['ball'])<12
                or t-1 not in run or t+1 not in run) for t in range(a+1,b)):continue
        if distance(track[release],frames[b]['ball'])>12:
            fits=[frames[t].get('transform') for t in range(release,b+1)]
            if not fits[0] or not fits[-1] or sum(bool(f) for f in fits)<.8*len(fits):continue
            vec=np.subtract(frames[b]['ball'][:2],track[release])
            pan=np.subtract(fits[-1][1],fits[0][1])
            if np.linalg.norm(pan)<18 or pan@vec<.75*np.linalg.norm(pan)*np.linalg.norm(vec):continue
        prev=l
        for t in range(l+1,r):
            f=frames[t]
            p=f[key][j]
            f['keeper_cue']=[key,j,kind,p.copy()]
            if t in nodes:
                prev=t
                f[key][j]=[-400-j,*track[t],4,lo]
                f['supports'][key][str(-400-j)]=[t]
                stats['keeper_camera']+=1
            else:
                nxt=min(u for u in nodes if u>t)
                f[key][j]=[-100-j,*track[t],5,lo]
                f['supports'][key][str(-100-j)]=[prev,nxt]
        for t in range(a+1,b):
            f=frames[t]
            f['keeper_release']=[key,j,release,f['ball'].copy()]
            xy=track[t] if t<=release else between(track[release],frames[b]['ball'][:2],(t-release)/(b-release))
            f['ball']=[*xy,6]
            f['supports']['ball']=[a,b]
            stats['keeper_ball']+=1


def observe(frames,model,raw,stats,shots,peaks=None):
    if not raw:return
    for lo,hi in shots(frames,True):
        if not frames[lo]['ball'] or any(len(frames[lo][k])!=11 for k in ('team','other')):continue
        if 'kick_view' in frames[lo]:
            kick_positions(frames,lo,hi,stats)
            continue
        paths=list(tracks(frames,model,raw,lo,hi))
        corner_setup(frames,lo,hi,stats)
        keeper_recovery(frames,lo,hi,paths,stats)
        if peaks:clearance(frames,model,peaks,lo,hi,stats)
        for path in paths:
            if path[0][1]!='cross' or len(path)<6:continue
            a,b=path[0][0],path[-1][0]
            target=np.median([p for _,_,p,*_ in path],axis=0).round(3).tolist()
            if min((distance(frames[i]['ball'],target) for i in range(max(lo,b-2),min(b+5,hi))
                    if frames[i]['ball'][2] in (1,3,4)),default=100)>5:continue
            for t,_,p,*_ in path:
                frames[t]['landing_cue']=[a,b,target]
                stats['landing_checks']+=1
            correct_flight(frames,lo,hi,a,b,target,stats)


def clearance(frames,model,peaks,lo,hi,stats):
    """Recover a clearance leaving the top of the frame after a crowded duel.

    Require a rising sequence of high-confidence image peaks, a supported
    launch neighbourhood, a follow pan and a corroborated landing. The
    vertical image coordinate is used only for testing upward motion.
    """
    observed=[t for t in range(lo,hi) if frames[t]['ball'][2] in (1,3,4)]
    for a,b in zip(observed,observed[1:]):
        if not 22<=b-a<=42 or not any(frames[t]['ball'][2]==7 for t in range(a+1,b)):continue
        origin=frames[a]['ball'][:2]
        target=frames[b]['ball'][:2]
        if b+1>=hi or frames[b+1]['ball'][2] not in (1,3,4):continue
        if distance(frames[b+1]['ball'],target)>5 or not 26<distance(origin,target)<64:continue
        if target[1]>origin[1]-25:continue
        fits={t:frames[t].get('transform') for t in range(a,b+1)}
        if not all(fits.values()):continue
        def bodies(t,p):
            return [q[1:3] for key in ('team','other') for q in frames[t][key]
                    if q[3] in (1,3,4) and distance(p,q[1:3])<6]
        if not bodies(b,target):continue
        for u in range(a+1,min(a+13,b-12)):
            seq=[peaks.get(t,[]) for t in range(u+1,u+5)]
            if not all(row and row[0][2]>.85 for row in seq):continue
            pixels=np.array([row[0][:2] for row in seq])
            if not (pixels[-1,1]<95 and np.max(np.diff(pixels[:,1]))<-13):continue
            x=np.array([rectify(pixels[i:i+1],model['lens'],model['ratio'])[0,0]*
                        fits[t][0]+fits[t][1][0] for i,t in enumerate(range(u+1,u+5))])
            dx=np.diff(x)
            if np.std(dx)>1.65 or not 1.2<abs(dx.mean())<7:continue
            start_x=x[0]-dx.mean()
            if (target[0]-start_x)*dx.mean()<=0:continue
            options=[p for p in bodies(u,origin) if abs(p[0]-start_x)<5]
            if not options:continue
            launch=min(options,key=lambda p:abs(p[0]-start_x))
            if distance(launch,origin)>2*(u-a):continue
            pan=np.array([fits[t][1] for t in range(u,b+1)])
            travel=(pan[:,0]-pan[0,0])/(target[0]-launch[0])
            if not .45<travel[-1]<1.35 or np.min(np.diff(travel))<-.06:continue
            if max(np.linalg.norm(np.diff(pan,axis=0),axis=1))>9:continue
            path={t:between(origin,launch,(t-a)/(u-a)) for t in range(a,u+1)}
            for t in range(u+1,b+1):
                progress=.6*(t-u)/(b-u)+.4*travel[t-u]/travel[-1]
                path[t]=between(launch,target,progress)
            if any(distance(path[t],path[t-1])>5.8 for t in range(a+1,b+1)):continue
            for t in range(a+1,b):
                f=frames[t]
                f['ball']=[*path[t],6]
                f['supports']['ball']=[a,b]
                f['clearance']=[u,launch,pixels.tolist()]
                stats['clearance']+=1
            break


def correct_flight(frames,lo,hi,a,b,target,stats):
    """Use a persistent landing cross to test a camera-only pass for parallax."""
    def ball(t):return frames[t]['ball']
    ends=[t for t in range(max(lo,b-1),min(b+4,hi))
          if ball(t)[2] in (1,3,4) and distance(ball(t),target)<4]
    if not ends:return
    end=min(ends,key=lambda t:distance(ball(t),target)+1.4*abs(t-b))
    for start in range(a,max(a-5,lo-1),-1):
        if ball(start)[2] not in (1,3,4) or not 7<=end-start<=22:continue
        if not 10<=distance(ball(start),ball(end))<=5.4*(end-start):continue
        inside=range(start+1,end)
        if any(ball(t)[2] not in (2,4) for t in inside):continue
        visible=[t for t in inside if ball(t)[2]==4]
        if len(visible)<max(5,.55*len(inside)):continue
        # A previous or later estimate must never lose a direct anchor.
        if any(any(start<j<end for j in frames[t]['supports'].get('ball',[]))
               for t in range(max(lo,start-48),min(hi,end+49)) if t not in inside):continue
        line={t:between(ball(start)[:2],ball(end)[:2],(t-start)/(end-start)) for t in inside}
        u=np.array([(t-start)/(end-start) for t in visible])
        lift=np.array([line[t][1]-ball(t)[1] for t in visible])
        arch=4*u*(1-u)
        height=lift@arch/(arch@arch)
        if not 7<=height<=54:continue
        # Apparent lift can be asymmetric as the ball approaches the camera.
        skew=arch*(2*u-1)
        tilt=np.clip((lift-height*arch)@skew/(skew@skew),-.55*height,.55*height)
        if np.median(abs(lift-height*arch-tilt*skew))>2.6:continue
        if max(abs(ball(t)[0]-line[t][0]) for t in visible)>6:continue
        if min(lift)<-1 or sum(lift>4)<4:continue
        for t in inside:
            f=frames[t]
            f['cross_flight']=[a,b,target,round(float(height),2),ball(t).copy()]
            f['ball']=[*line[t],5]
            f['supports']['ball']=[start,end]
            stats['cross_corrected']+=1
        break


def corner_setup(frames,lo,hi,stats):
    """Distinguish a restart taker from an outfielder running across the field."""
    for t in range(lo,hi):
        if frames[t].get('restart',[None])[0]!='corner':continue
        if t>lo and frames[t-1].get('restart',[None])[0]=='corner':continue
        end=next((i for i in range(t,hi) if frames[i].get('restart',[None])[0]!='corner'),hi)
        if end+5>=hi or end-t<8:continue
        spot=frames[t]['ball'][:2]
        options=[]
        for key in ('team','other'):
            for j in range(11):
                history=[u for u in range(end,end+6) if frames[u][key][j][3] in (1,3,4)
                         and distance(frames[u][key][j][1:3],spot)<2.5]
                if len(history)>=4:options.append((key,j,history))
        if len(options)!=1:continue
        key,j,history=options[0]
        anchor=history[0]
        mark=frames[anchor][key][j][1:3]
        if any(frames[i][key][j][3]<6 for i in range(t,anchor)):continue
        if not any(frames[i][key][j][3]==7 for i in range(t,anchor)):continue
        start=t
        if start>lo:
            prev=frames[start-1][key][j][1:3]
            # Do not credit the unobserved relocation to the restart spot.
            start+=int(np.ceil(distance(prev,mark)/1.8))
            if start>=end:continue
            for i in range(t,start):
                if frames[i][key][j][3]!=7:break
            else:
                for i in range(t,start):
                    frames[i][key][j][1:3]=between(prev,mark,(i-t+1)/(start-t+1))
            if distance(frames[start-1][key][j][1:3],mark)>2.5:continue
        for i in range(start,anchor):
            f=frames[i]
            p=f[key][j]
            p[1:4]=[*mark,6]
            f['supports'][key][str(p[0])]=history
            f.setdefault('corner_setup',{})[key]=[j,t,end]
            stats['corner_setup']+=1


def corner_shots(frames,raw,shots):
    """Recognize a dedicated kick camera. Require a matching wide view on exit."""
    for lo,hi in shots(frames,True):
        if not 10<=hi-lo<=90 or hi>=len(frames) or not frames[hi]['live']:continue
        if any(f.get('transform') for f in frames[lo:hi]):continue
        signs={t:r[1] for t in range(lo,hi) for r in raw.get(t,()) if r[0]=='corner'}
        if len(signs)<.85*(hi-lo) or len(set(signs.values()))!=1:continue
        if min(signs)>lo+2 or max(signs)<hi-3:continue
        sign=signs[min(signs)]
        goal=208 if sign>0 else 14
        views=[f['transform'][1] for f in frames[hi:hi+6] if f.get('transform') and f['live']]
        if len(views)<3 or not all(abs(v[0]-goal)<32 and v[1]>75 for v in views):continue
        yield lo,hi,goal,sorted(signs)


def discard_transition(frames,raw,shots):
    # The fading wide-shot HUD can persist for a few samples over a kick
    # camera. Keep independent peer pixels. Never bridge the old formation.
    for lo,hi,goal,ticks in corner_shots(frames,raw,shots):
        if any(p[3] in (1,4) for f in frames[lo+5:hi] for key in ('team','other') for p in f[key]):continue
        for t in range(lo,hi):
            f=frames[t]
            f['kick_view']=[goal,ticks[0],ticks[-1],len(ticks)]
            if t not in ticks:f['kick_edge']=True
            for key in ('team','other'):
                removed=[p for p in f[key] if p[3]!=3]
                if removed:f.setdefault('transition',{})[key]=removed
                f[key]=[p for p in f[key] if p[3]==3]
            if f['ball']:
                f.setdefault('transition',{})['ball']=f['ball']
                f['ball']=None


def kick_positions(frames,lo,hi,stats):
    if 'kick_view' not in frames[lo]:return
    goal,first,last,count=frames[lo]['kick_view']
    side=[]
    for key in ('team','other'):
        # Determine the attacking side by its own distant keeper in the
        # aligned view. The isolated slot cannot inherit a player name.
        back=sum(any(p[3]==3 and distance(p[1:3],(222-goal,64))<9 for p in f[key])
                 for f in frames[lo:hi])
        if back<6:continue
        absent=[j for j in range(11) if all(f[key][j][3]==7 for f in frames[lo:hi])]
        if len(absent)==1:side.append((key,absent[0]))
    x=goal-1 if goal==208 else goal+1
    for t in range(lo,hi):
        f=frames[t]
        f['ball']=[x,116,6]
        f['supports']['ball']=[first,last]
        stats['corner_camera_ball']+=1
        if len(side)==1:
            key,j=side[0]
            p=f[key][j]
            p[1:4]=[x,119,6]
            f['supports'][key][str(p[0])]=[first,last]
            f['kick_body']=[key,j]
            stats['corner_camera_player']+=1
