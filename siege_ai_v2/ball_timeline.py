"""Camera-time ball evidence. Supplemental hypotheses never change observed control."""
from collections import Counter
from math import hypot,dist,isfinite,ceil

TEAMS=('HOME','AWAY')


def motion_votes(detail,boundaries):
    """Use only the detected ball and bodies. No previous team or controller label."""
    feet=detail.get('feet')
    if feet is None:return {},set()
    fps=detail['fps']
    if len(feet)!=len(detail['live']):raise ValueError('Body timeline mismatch')
    contested=set()
    flight={p['sample'] for p in detail.get('flight_checks',[])}
    votes={}
    run=[]
    def finish():
        if len(run)<max(3,ceil(.33*fps)+1):return
        # A ball flying past a body can be close for a frame. Require a sustained
        # small relative offset and at least two observations close to the feet.
        if sum(hypot(dx,dy)<.47 for _,_,_,dx,dy in run)<2:return
        if max(p[4] for p in run)-min(p[4] for p in run)>.64:return
        # A monotone sweep from one side of the body to the other is a
        # passing ball even if each individual step was close to the feet.
        offsets=[p[3:5] for p in run]
        drift=dist(offsets[0],offsets[-1])
        if drift>.64 and drift>=.83*sum(dist(a,b) for a,b in zip(offsets,offsets[1:])):return
        if max(dist(p[1][:2],run[0][1][:2]) for p in run)<.12*run[0][1][2]:return
        for i,_,team,_,_ in run:votes[i]=team
    for i,(ball,rows) in enumerate(zip(detail['ball'],feet,strict=True)):
        if i in boundaries:
            finish()
            run=[]
        ranks=[]
        if ball and i not in flight and detail['live'][i] and ball[2]>=.55:
            for x,y,h,team in rows:
                if h<14 or team not in TEAMS:continue
                dx,dy=(ball[0]-x)/h,(ball[1]-y)/h
                gap=hypot(dx,1.35*dy)
                if gap<1.10:ranks.append((gap,team,(x,y,h),dx,dy))
        ranks.sort()
        if ranks and ranks[0][0]<=.72 and any(r[1]!=ranks[0][1] and r[0]<=ranks[0][0]+.28 for r in ranks):
            contested.add(i)
        if not ranks or ranks[0][0]>.72 or abs(ranks[0][4])>.42 or i in contested:
            finish()
            run=[]
            continue
        _,team,body,dx,dy=ranks[0]
        if run:
            _,prev,side,u,v=run[-1]
            if (team!=side or min(body[2],prev[2])<.7*max(body[2],prev[2])
                    or dist(body[:2],prev[:2])>min(prev[2],body[2])*(.65+5/fps)
                    or hypot(dx-u,dy-v)>.24+1.6/fps):
                finish()
                run=[]
        run.append((i,body,team,dx,dy))
    finish()
    return votes,contested


def boundaries_for(detail):
    inactive=set(detail['stationary'])|{i for i,v in enumerate(detail['live']) if not v}
    return set(detail['cuts'])|inactive|{i+1 for i in inactive}


def compact_motion(detail,feet):
    """Keep local camera cues when a report does not retain every player's box."""
    votes,crowded=motion_votes(dict(detail,feet=feet),boundaries_for(detail))
    return dict(schema=1,votes=[[i,side] for i,side in votes.items()],crowded=sorted(crowded))


def camera_motion(detail,boundaries):
    if detail.get('feet') is not None:return motion_votes(detail,boundaries)
    cached=detail.get('relative_motion')
    if not cached or cached.get('schema')!=1:return {},set()
    votes=dict(cached['votes'])
    contested=set(cached['crowded'])
    if (len(votes)!=len(cached['votes']) or contested.intersection(votes)
            or any(t not in TEAMS for t in votes.values())
            or any(type(i) is not int or not 0<=i<len(detail['live']) or
                   not detail['live'][i] or not detail['ball'][i] for i in set(votes)|contested)):
        raise ValueError('Invalid motion cues')
    return votes,contested


def travel(path,a,b,fps):
    """Conservative screen-space travel between two observed contacts."""
    if b-a<3 or b-a>1.7*fps:return False
    points=path[a:b+1]
    if any(not p or p[2]<.50 for p in points):return False
    steps=[dist(p[:2],q[:2]) for p,q in zip(points,points[1:])]
    chord=dist(points[0][:2],points[-1][:2])
    return max(steps)<=8+420/fps and chord>=max(48,.92*sum(steps)) and min(steps)>2


def timing(path,a,b,fps,boundaries):
    """Review windows enclosing an observed screen-space transit. Never an exact touch."""
    steps=[dist(path[i][:2],path[i+1][:2]) for i in range(a,b)]
    threshold=max(3,.35*max(steps))
    first=next(i for i,v in enumerate(steps,a) if v>=threshold)
    last=max(i for i,v in enumerate(steps,a) if v>=threshold)+1
    left=a-1 if a>0 and a not in boundaries and a-1 not in boundaries and path[a-1] else a
    right=b+1 if b+1<len(path) and b+1 not in boundaries and path[b+1] else b
    return dict(release_window=[left,min(b,first+1)],arrival_window=[max(a,last-1),right],
                exact_touch=False)


def camera_estimates(detail,boundaries):
    """Replace an isolated weak spike for playback only. Four trusted flanks required."""
    path=detail['ball']
    estimates={}
    fps=detail['fps']
    for i in range(2,len(path)-2):
        m=path[i]
        if not m or m[2]>=.8 or any(detail['contacts'][i-1:i+2]):continue
        if any(t in boundaries for t in range(i-2,i+3)):continue
        p,a,_,b,q=path[i-2:i+3]
        if any(not x or x[2]<.85 for x in (p,a,b,q)):continue
        center=[(a[j]+b[j])/2 for j in (0,1)]
        if dist(center,m[:2])<=42:continue
        if max(dist(p[:2],a[:2]),dist(a[:2],b[:2])/2,dist(b[:2],q[:2]))>6+300/fps:continue
        errors=sorted(dist(center,[2*y[j]-x[j] for j in (0,1)]) for x,y in ((p,a),(q,b)))
        if errors[0]>12 or errors[1]>26:continue
        estimates[i]=center
    return estimates


def decode(detail,ledger):
    n=len(detail['live'])
    fps=detail['fps']
    if (not isfinite(fps) or not 3<=fps<=30 or ledger['fps']!=fps or ledger['start']!=detail['offset']
            or ledger['match_id']!=detail['match_id'] or ledger['model']!=detail['model']
            or not ledger['control_key'] or sum(ledger['samples'].values())!=n
            or any(len(detail[k])!=n for k in ('ball','contacts','contact_points'))):
        raise ValueError('Unbound ball timeline')
    stopped=set(detail['stationary'])
    cuts=set(detail['cuts'])
    inactive=stopped|{i for i,v in enumerate(detail['live']) if not v}
    boundaries=boundaries_for(detail)
    strict={}
    for s in ledger['spans']:
        if s['team'] not in TEAMS or not s['samples']:raise ValueError('Invalid team anchor')
        for i in s['samples']:
            if (not 0<=i<n or i in strict or i in inactive or not detail['ball'][i]
                    or detail['contacts'][i]!=s['team'] or not detail['contact_points'][i]):
                raise ValueError('Invalid control evidence')
            strict[i]=s['team']
    votes,contested=camera_motion(detail,boundaries)
    secondary=set(detail.get('supplemental',[]))
    states=[]
    for i,ball in enumerate(detail['ball']):
        if not detail['live'][i]:state='excluded'
        elif i in stopped:state='stationary'
        elif i in strict:state=strict[i]
        elif not ball:state='unseen'
        elif i in contested:state='crowded'
        elif i in votes and i not in secondary and detail['contacts'][i] in (votes[i],None):
            state='motion_'+votes[i]
        elif detail['contacts'][i]:state='brief'
        else:state='visible'
        states.append(state)
    links=[]
    anchors=sorted(strict)
    for a,b in zip(anchors,anchors[1:]):
        if b==a+1 or b-a>1.7*fps or any(i in boundaries for i in range(a+1,b+1)):continue
        if any(i in secondary for i in range(a,b+1)):continue
        inside=range(a+1,b)
        if any(states[i]!='visible' for i in inside):continue
        if not travel(detail['ball'],a,b,fps):continue
        for i in inside:states[i]='travel'
        links.append(dict(first=a,last=b,release=strict[a],arrival=strict[b],
                          **timing(detail['ball'],a,b,fps,boundaries)))
    runs=[]
    for i,state in enumerate(states):
        if not runs or runs[-1][2]!=state or i in cuts:runs.append([i,i+1,state])
        else:runs[-1][1]=i+1
    camera=None
    if not ledger.get('track_key') and detail.get('resolution')==[960,540]:
        frames=[]
        for i,b in enumerate(detail['ball']):
            if not b or not detail['live'][i]:frames.append(None)
            else:frames.append([*b[:2],detail['contacts'][i],detail['contact_points'][i]])
        camera=dict(start=ledger['start'],fps=fps,frames=frames,cuts=sorted(boundaries),
                    estimates=camera_estimates(detail,boundaries))
    return dict(schema=1,match_id=ledger['match_id'],control_key=ledger['control_key'],camera=camera,
                track_key=ledger.get('track_key'),start=ledger['start'],fps=fps,samples=n,
                intervals=runs,counts=dict(Counter(states)),travel=links,action_eligible=False)

