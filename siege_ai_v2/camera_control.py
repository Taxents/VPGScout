"""Candidate changes of control from camera observations. No attribution or world coordinates."""
import math
from .ball_path import select


def controller(icons,players):
    """Match the active marker to a body. This never establishes a touch by itself."""
    if len(icons)!=1:return None
    x,y=icons[0]
    matches=[]
    for u,v,h,team in players:
        d=math.hypot(u-x,(v-h)-(y+22))
        if d<=max(10,.42*h):matches.append((d,team,u,v,h))
    matches.sort()
    if not matches or (len(matches)>1 and matches[1][0]<matches[0][0]+5):return None
    _,team,u,v,h=matches[0]
    return (team,u,v,h)


def measure(ball,bodies,icon):
    """Horizontal/vertical distances in visible body heights. Reject aerial ambiguity."""
    if ball is None:return None
    x,y,score=ball
    ranks=[]
    for u,v,h,team in bodies:
        if h<12 or y<v-.48*h or y>v+.50*h:continue
        d=math.hypot(x-u,y-v)/h
        if d>.82:continue
        selected=bool(icon and icon[0]==team and math.dist(icon[1:3],(u,v))<6)
        ranks.append((d-.11*selected,team,u,v,h,selected))
    if not ranks:return None
    ranks.sort()
    d,team,u,v,h,selected=ranks[0]
    if any(t!=team and gap-d<.19 for gap,t,*_ in ranks[1:]):return None
    if d>(.67 if selected else .52):return None
    return (team,u,v,h)


def halt_mask(path,fps,cuts):
    """A stationary observed ball can be a set piece. Block changes through these spells."""
    stopped=set()
    start=None
    for i,p in enumerate(path+[None]):
        if start is not None and (i in cuts or not p or math.dist(p[:2],path[start][:2])>4):
            if i-start>=max(4,math.ceil(fps*1.25)):
                stopped.update(range(start,i))
            start=None
        if p and start is None:start=i
    return stopped


def spells(path,players,icons,fps,live,cuts,points=None,*,airborne=()):
    if not len(path)==len(icons)==len(live)==len(players):raise ValueError('Camera timeline mismatch')
    cuts=set(cuts)
    stopped=halt_mask(path,fps,cuts)
    spans=[]
    segment=0
    touches=[]
    for i,(p,bodies,badges,ok) in enumerate(zip(path,players,icons,live)):
        if not ok or i in cuts or i in stopped:segment+=1
        if not ok or i in stopped or i in airborne:
            touches.append(None)
            continue
        marked=controller(badges,bodies)
        contact=measure(p,bodies,marked)
        if points is not None and contact:
            side,u,v,h=contact
            # Two overlapping teammates can establish team control but not an
            # individual body. Keep such contacts anonymous.
            close=[b for b in bodies if b[3]==side and math.dist(b[:2],(u,v))<.55*h]
            if len(close)==1:points[i]=[u,v,h]
        touches.append(contact[0] if contact else None)
        player=contact or marked
        if player is None:continue
        team,x,y,h=player
        prev=spans[-1] if spans else None
        dt=(i-prev['end'])/fps if prev else None
        # A readable tag can disappear while two players overlap. Join only
        # when its kit, displacement and the unbroken shot still agree.
        if (not prev or prev['team']!=team or prev['segment']!=segment or dt>.75
                or (airborne and any(j in airborne for j in range(prev['end']+1,i)))
                or math.dist((x,y),prev['last'])>h*(.76+dt*5)):
            prev=dict(team=team,segment=segment,start=i,first=(x,y),samples=0,contact=[],markers=[],relative=[])
            spans.append(prev)
        prev.update(end=i,last=(x,y),samples=prev['samples']+1)
        if contact:
            prev['contact'].append(i)
            prev['relative'].append(((p[0]-x)/h,(p[1]-y)/h))
        if marked and marked[0]==team:prev['markers'].append(i)
    def established(s):
        if len(s['markers'])>=3 and s['end']-s['start']>=.30*fps:return True
        # A pass travelling straight past two stationary players creates two
        # close frames for each. Require some co-motion for unmarked spells.
        for n in range(1,len(s['contact'])):
            dt=(s['contact'][n]-s['contact'][n-1])/fps
            if dt<=.52 and math.dist(*s['relative'][n-1:n+1])<=.22+dt*1.9:return True
        return False
    return [s for s in spans if established(s)],touches,stopped


def changes(path,spans,fps,offset):
    output=[]
    for a,b in zip(spans,spans[1:]):
        if a['team']==b['team'] or a['segment']!=b['segment']:continue
        i,j=a['end'],b['start']
        dt=(j-i)/fps
        if dt>1.85 or math.dist(a['last'],b['first'])>90+320*dt:continue
        # Both endpoints need local ball evidence. Give occluded touches a short
        # observation window. Marker-only endpoints remain explicitly unresolved.
        seen_a=[k for k in a['contact'] if i-k<=fps*1.35]
        seen_b=[k for k in b['contact'] if k-j<=fps*1.35]
        # On a delivery the selected player can remain the passer until
        # reception. Count an earlier release only if the ball visibly travels.
        if not seen_a and a['contact']:
            release=a['contact'][-1]
            travel=[k for k in range(release,i+1) if path[k]]
            if (i-release<=2*fps and len(travel)>=4 and
                    max(v-u for u,v in zip(travel,travel[1:]))<=fps*.55 and
                    all(math.dist(path[u][:2],path[v][:2])<=8+(v-u)*420/fps for u,v in zip(travel,travel[1:])) and
                    math.dist(path[release][:2],path[travel[-1]][:2])>=32):
                seen_a=[release]
        def near(at,xy):
            return [k for k in range(max(a['start'],at-round(.52*fps)),min(b['end'],at+round(.52*fps))+1)
                    if path[k] and math.dist(path[k][:2],xy)<=32+abs(k-at)*70/fps]
        close_a=near(i,a['last'])
        close_b=near(j,b['first'])
        if not (close_a or seen_a) or not (close_b or seen_b):continue
        evidence=set(seen_a+seen_b+close_a+close_b)
        if seen_a and close_b:
            evidence.update(k for k in range(seen_a[-1],close_b[-1]) if path[k])
        if len(evidence)<3:continue
        if not seen_a and not seen_b:continue
        kind='visible contacts' if len(seen_a)>=2 and len(seen_b)>=2 else 'partial contact'
        output.append(dict(timestamp_s=round(j/fps,3),vod_s=round(offset+j/fps,3),team=b['team'],
            previous_team=a['team'],previous_s=round(i/fps,3),evidence=kind,
            contacts=[len(seen_a),len(seen_b)],markers=[len(a['markers']),len(b['markers'])]))
    return output


def analyze(rows,players,icons,fps,live,cuts,offset=0,*,radar=None):
    supplemental=[]
    path=select(rows,fps,live,cuts,supplemental=supplemental)
    points=[None]*len(path)
    flight={}
    if radar:
        from .flight_radar import guard_contacts
        flight=guard_contacts(path,players,fps,live,cuts,radar)
    spans,touches,stopped=spells(path,players,icons,fps,live,cuts,points,airborne=flight)
    events=changes(path,spans,fps,offset)
    result=dict(status='review only',fps=fps,offset=offset,resolution=[960,540],
                observations=sum(bool(p) for p in path),contact_samples=sum(x is not None for x in touches),
                stationary_samples=len(stopped),segments=len(spans),changes=events,ball=path,contacts=touches,
                contact_points=points,cuts=sorted(map(int,cuts)),
                live=[bool(ok) for ok in live],stationary=sorted(stopped),
                control_spans=[[s['team'],s['contact']] for s in spans if len(s['contact'])>=2])
    from .contact_context import capture
    if flight:result['flight_checks']=list(flight.values())
    if supplemental:result['supplemental']=supplemental
    result['context']=capture(players,icons,result,controller)
    return result
