"""Visible passing geometry during observed control. No interpolation or predicted intentions."""
from collections import Counter,defaultdict
from math import hypot,ceil
from statistics import median


def measure(origin,target,rivals):
    """Distances to the interior of a straight ground route and to its receiving point."""
    dx,dy=target[0]-origin[0],target[1]-origin[1]
    length=hypot(dx,dy)
    if not 6<=length<=38 or not rivals:return
    interior=[]
    room=105
    for tid,(x,y) in rivals.items():
        room=min(room,hypot(x-target[0],y-target[1]))
        x-=origin[0]
        y-=origin[1]
        along=(x*dx+y*dy)/length
        if 2<=along<=length-2:
            interior.append((abs(x*dy-y*dx)/length,tid))
    interior.sort()
    closest,tid=interior[0] if interior else (None,None)
    second=interior[1][0] if len(interior)>1 else None
    if closest is not None and closest<=1.8:
        if second is None or second>=3:kind='One visible screen'
        elif second<=1.8:kind='Shared screen'
        else:kind='Nearby cover'
    elif room<3:kind='Receiver closely marked'
    elif (closest is None or closest>=3) and room>=4:kind='Visible space'
    else:kind='Narrow margin'
    return dict(kind=kind,nearest=tid if closest is not None and closest<=1.8 else None,
                clearance=closest,second=second,room=room,length=length)


def graph(f,team):
    if not f.is_live or not f.ball or f.ball.source not in ('both','camera_contact') or f.control_track is None:return
    own,rivals=(f.home_players,f.away_players) if team=='HOME' else (f.away_players,f.home_players)
    if not (7<=len(own)<=11 and 9<=len(rivals)<=11):return
    if len({p.track_id for p in own+rivals})!=len(own)+len(rivals):return
    origin=(f.ball.x_m,f.ball.y_m)
    holder=next((p for p in own if p.track_id==f.control_track),None)
    if not holder or holder.source not in ('radar','camera_foot') or hypot(holder.x_m-origin[0],holder.y_m-origin[1])>3.5:return
    defenders={p.track_id:(p.x_m,p.y_m) for p in rivals if p.source in ('radar','camera_foot')}
    if len(defenders)!=len(rivals):return
    sign=1 if team=='HOME' else -1
    line=sorted((sign*x for x,_ in defenders.values()),reverse=True)[1]
    routes={}
    for p in own:
        if p.track_id==f.control_track or p.source!='radar':continue
        target=(p.x_m,p.y_m)
        gain=(target[0]-origin[0])*sign
        if gain<4:continue
        # Exclude targets clearly beyond the observed line. Never adjudicate offside.
        if (target[0]-52.5)*sign>0 and sign*target[0]>line+1:continue
        row=measure(origin,target,defenders)
        if not row:continue
        row.update(target=target,origin=origin,gain=gain,defenders=len(defenders),holder=(holder.x_m,holder.y_m),
                   camera=f.ball.source=='camera_contact',
                   screen=defenders.get(row['nearest']),controller=f.control_track)
        routes[p.track_id]=row
    for k,row in routes.items():
        row['alternatives']={q:v['target'] for q,v in routes.items() if q!=k and v['kind']=='Visible space'}
    return routes


def build(result,ledger,log):
    fps=ledger['fps']
    if (log['track_key']!=result.summary['track_key'] or log['track_key']!=ledger['track_key']
            or log['match_id']!=ledger['match_id'] or log['match_id']!=result.summary['match_id']
            or log['samples']!=len(result.frames) or log['fps']!=fps or log['control_key']!=ledger['control_key']):
        raise ValueError('Different lane evidence revision')
    people=defaultdict(list)
    for p in log['players']:
        if not p['uid']:continue
        for start,end,tid,_ in p['intervals']:
            if tid is not None:people[tid].append((start,end,p['uid'],p['team']))
    def participant(tid,first,last,team):
        matches=[uid for a,b,uid,s in people.get(tid,()) if s==team and a<=first<=last<b]
        return matches[0] if len(matches)==1 else None
    rows=[]
    eligible=total=0
    for j,span in enumerate(ledger['spans']):
        team=span['team']
        opposite='AWAY' if team=='HOME' else 'HOME'
        active={}
        def finish(tid,path):
            if len(path)<max(3,ceil(.3*fps)+1):return
            first,last=path[0][0],path[-1][0]
            r=path[-1][1]
            def mid(field):
                vals=[s[field] for _,s in path if s[field] is not None]
                return round(median(vals),2) if len(vals)==len(path) else None
            def display(pt):
                if pt is None:return
                x,y=pt
                return [round(105-x,2),round(68-y,2)] if result.orientation[last] else list(pt)
            common=set.intersection(*(set(s['alternatives']) for _,s in path))
            common=sorted(k for k in common if all(hypot(a[0]-b[0],a[1]-b[1])<=1+12/fps
                for a,b in zip([s['alternatives'][k] for _,s in path],[s['alternatives'][k] for _,s in path[1:]])))
            def geometry(s):
                return [display(s[k]) for k in ('origin','target','screen')]+[display(s['alternatives'][k]) for k in common]
            rows.append(dict(span=j,team=team,first=first,last=last,kind=r['kind'],
                receiver_track=tid,screen_track=r['nearest'],controller_track=r['controller'],
                receiver_uid=participant(tid,first,last,team),screen_uid=participant(r['nearest'],first,last,opposite),
                clearance_m=mid('clearance'),next_clearance_m=mid('second'),receiver_room_m=mid('room'),
                gain_m=mid('gain'),length_m=mid('length'),defenders_min=min(s['defenders'] for _,s in path),
                camera_samples=sum(s['camera'] for _,s in path),
                other_routes=len(common),geometry=[geometry(s) for _,s in path]))
        for i in span['samples']:
            total+=1
            g=graph(result.frames[i],team)
            if g is not None:eligible+=1
            pending={}
            for tid,row in (g or {}).items():
                path=active.get(tid)
                if path:
                    t,prev=path[-1]
                    continuous=(t+1==i and i not in result.cuts and result.orientation[i]==result.orientation[t]
                        and all(prev[k]==row[k] for k in ('kind','nearest','controller'))
                        and all(hypot(a[0]-b[0],a[1]-b[1])<=1+v/fps for a,b,v in
                            [(prev[k],row[k],v) for k,v in [('origin',16),('target',12),('screen',12),('holder',12)] if row[k] is not None]))
                    if not continuous:finish(tid,path);path=[]
                pending[tid]=(path or [])
                pending[tid].append((i,row))
            for tid,path in active.items():
                if tid not in pending:finish(tid,path)
            active=pending
        for tid,path in active.items():finish(tid,path)
    rows.sort(key=lambda r:(r['last'],r['receiver_track']))
    return dict(schema=1,match_id=log['match_id'],control_key=log['control_key'],track_key=log['track_key'],
                action_eligible=False,eligible_samples=eligible,control_samples=total,
                counts=dict(Counter(r['kind'] for r in rows)),routes=rows)
