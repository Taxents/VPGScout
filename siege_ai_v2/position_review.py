"""Spatial review from observed radar samples. No inference of touches or intent."""
from math import hypot,ceil
from bisect import bisect_left,bisect_right
from statistics import median
from .radar_world import meters
from .roster_evidence import unique_members


def keeper_anchor(data):
    """Require independent lineup, repeated pre-game reads and a clear kickoff assignment."""
    tr=data['tracking']
    lobby=data.get('lobby') or {}
    if lobby.get('side')!=tr['side']:return
    members=unique_members(data['players'])
    keepers=[p for p in members.values() if p['side']==tr['side'] and p.get('role')=='GK']
    if len(keepers)!=1:return
    uid=keepers[0]['uid']
    def slot(rows):
        found=[p for p in rows if p.get('role')=='GK' or p.get('uid')==uid]
        if len(found)!=1:return
        p=found[0]
        if (p.get('uid')==uid and p['role']=='GK' and not p.get('conflict') and
                p.get('exact_reads',0)>=2 and len(set(p.get('exact_times',[])))>=2):
            return p
    a,b=slot(lobby.get('slots',[])),slot(tr['slots'])
    if not a or not b or len(set(a['exact_times'])&set(b['exact_times']))<2:return
    k=b.get('symbol')
    if not k or b.get('clear',0)<2 or b.get('margin',0)<4 or b.get('reads',0)<2:return
    if sum(s.get('symbol')==k for s in tr['slots'])!=1:return
    if not any(p['vpg_user_id']==uid and p['symbol']==k and p['role']=='GK' and not p.get('tentative')
               for p in data.get('review_players',[])):return
    return uid,k


def chunks(points,cuts,fps):
    """Split at every missing observation, cut, identity break or implausible step."""
    seq=[]
    for p in points:
        if seq:
            q=seq[-1]
            if (p[0]!=q[0]+1 or p[0] in cuts or p[1]!=q[1] or
                    hypot(q[2]-p[2],q[3]-p[3])>1.1+12/fps):
                yield seq
                seq=[]
        seq.append(p)
    if seq:yield seq


def keeper_points(data,result,k):
    tr=data['tracking']
    side=tr['side']
    blocked={i for w in data.get('disputed_tracks',[]) if w['symbol']==k for i in range(w['first'],w['last']+1)}
    for i,f in enumerate(result.frames):
        if not f.is_live or result.orientation[i] is None or i in blocked:continue
        row=tr['frames'][i]
        markers=[p for p in row['team'] if p[0]==k]
        if len(markers)!=1 or not 6<=len(row['team'])<=11 or not 6<=len(row['other'])<=11:continue
        _,u,v,segment,q=markers[0]
        if q<.90 or not 13<=u<=210 or not 10<=v<=118:continue
        x,y=meters(u,v,result.orientation[i])
        if side:x,y=105-x,68-y
        # The opposing end provides a second check against a reversed pitch.
        peers=(f.home_players,f.away_players)[side]
        rivals=(f.away_players,f.home_players)[side]
        def depth(p):return 105-p.x_m if side else p.x_m
        if not any(depth(p)>80 and abs(p.y_m-34)<17 and p.source=='radar' for p in rivals):continue
        if not any(p.source=='radar' and abs(depth(p)-x)<.02 and
                   abs((68-p.y_m if side else p.y_m)-y)<.02 for p in peers):continue
        if x>30 or abs(y-34)>24:continue
        if sum(depth(p)<=x+1.5 for p in peers)!=1:continue
        yield i,segment,round(x,2),round(y,2)


def windows(seq,fps,keeper):
    """Report contiguous motion and holds, including changes away from the ball."""
    width=max(3,round(fps))
    j=0
    while j+width<len(seq):
        a,b=seq[j],seq[j+width]
        dx,dy=b[2]-a[2],b[3]-a[3]
        extent=max(hypot(p[2]-a[2],p[3]-a[3]) for p in seq[j:j+width+1])
        if extent<=1.6:
            kind='Held position'
        elif hypot(dx,dy)<(2.5 if keeper else 4):
            kind='Short movement'
        elif abs(dy)>abs(dx):
            kind='Shift right' if dy>0 else 'Shift left'
        elif dx>0:kind='Step out' if keeper else 'Advance'
        else:kind='Drop back'
        yield a[0],b[0],kind
        j+=width


def describe(points,world,side,controls):
    start,end=points[0][0],points[-1][0]
    team=('HOME','AWAY')[side]
    states=[]
    other_dist=[]
    ball_dist=[]
    behind=[]
    for i,_,x,y in points:
        f=world[i]
        states.append(controls.get(i))
        rivals=(f.away_players,f.home_players)[side]
        if len(rivals)>=8:
            other_dist.append(min(hypot(x-(105-p.x_m if side else p.x_m),y-(68-p.y_m if side else p.y_m)) for p in rivals))
        if f.ball:
            bx,by=(105-f.ball.x_m,68-f.ball.y_m) if side else (f.ball.x_m,f.ball.y_m)
            ball_dist.append(hypot(x-bx,y-by))
            behind.append(x<bx-1)
    summary=dict(first=start,last=end,advance=round(points[-1][2]-points[0][2],1),
                 lateral=round(points[-1][3]-points[0][3],1),depth=round(median(p[2] for p in points),1),
                 ball_samples=len(ball_dist),opposition_samples=len(other_dist))
    if len(set(states))==1 and states[0]:
        summary['control']='Team' if states[0]==team else 'Opponent'
    if len(ball_dist)==len(points):
        summary['ball_range']=round(min(ball_dist),1)
        if all(behind):summary['goal_side_of_ball']=True
    if len(other_dist)==len(points):summary['nearest_visible_rival']=round(min(other_dist),1)
    return summary


class PassageContext:
    """Reference observations inside one uninterrupted view. Never fill control gaps."""
    def __init__(self,result,log,controls):
        self.fps=log['fps']
        self.controls=controls
        self.ticks=sorted(i for i in controls if result.frames[i].is_live)
        self.boundaries=sorted(set(result.cuts)|{i for i,f in enumerate(result.frames) if not f.is_live})
        self.changes=sorted((e['interval'][1],e['event'],e) for e in log.get('changes',[])
                            if result.frames[e['interval'][0]].is_live and result.frames[e['interval'][1]].is_live)
        self.ends=[r[0] for r in self.changes]

    def attach(self,clip,side):
        a,b=clip['first'],clip['last']
        team=('HOME','AWAY')[side]
        limit=round(3*self.fps)
        n=bisect_right(self.boundaries,a)
        lo=max(a-limit,self.boundaries[n-1] if n else 0)
        hi=min(b+limit,self.boundaries[n]-1 if n<len(self.boundaries) else b+limit)
        observed=self.ticks[bisect_left(self.ticks,a):bisect_right(self.ticks,b)]
        if observed:
            own=sum(self.controls[i]==team for i in observed)
            clip['control_samples']=[own,len(observed)-own]
        if 'control' not in clip:
            before=bisect_left(self.ticks,a)-1
            after=bisect_right(self.ticks,b)
            for label,j in (('prior',before),('next',after)):
                if 0<=j<len(self.ticks) and lo<=self.ticks[j]<=hi:
                    i=self.ticks[j]
                    clip[label]=[i,'Team' if self.controls[i]==team else 'Opponent']
        links=[]
        for end,event,e in self.changes[bisect_left(self.ends,lo):bisect_right(self.ends,hi)]:
            first=e['interval'][0]
            if first<lo or first>end:continue
            links.append(dict(event=event,first=first,last=end,status=e['status'],
                              gaining='Team' if e['team']==team else 'Opponent'))
        if links:clip['changes']=links


def build(data,result,log):
    tr=data['tracking']
    if (log['track_key']!=data['track_key'] or log['track_key']!=result.summary['track_key'] or
            log['control_key']!=data['control']['control_key'] or log['samples']!=len(result.frames)
            or len(tr['frames'])!=len(result.frames) or tr['fps']!=log['fps']):
        raise ValueError('Mismatched position evidence')
    controls={i:s['team'] for s in data['control']['spans'] for i in s['samples']}
    fps=tr['fps']
    passages=PassageContext(result,log,controls)
    from .marker_bridge import prepare,find
    from .pair_movement import measure
    motion=data.get("motion",{})
    bridge_context=prepare(data) if motion.get("track_key")==log["track_key"] and "boundaries" in motion else None
    boundaries=set(motion.get("boundaries",[]))
    anchor=keeper_anchor(data)
    for p in log['players']:
        uid=p['uid']
        if not uid:continue
        side=int(p['team']=='AWAY')
        keeper=bool(anchor and uid==anchor[0])
        if keeper:
            symbol=anchor[1]
            points=keeper_points(data,result,symbol)
        else:
            symbols={a['symbol'] for a in result.identities.values() if a['vpg_user_id']==uid}
            if len(symbols)!=1:continue
            symbol=next(iter(symbols))
            points=[]
            for first,end,tid,state in p['intervals']:
                if tid is None:continue
                for i in range(first,end):
                    f=result.frames[i]
                    if not f.is_live:continue
                    rows=(f.home_players,f.away_players)[side]
                    actor=next((v for v in rows if v.track_id==tid and v.source=='radar'),None)
                    if actor:
                        x,y=actor.x_m,actor.y_m
                        points.append((i,tid,105-x if side else x,68-y if side else y))
        intervals=[]
        clips=[]
        depths=[]
        for seq in chunks(points,result.cuts,fps):
            if len(seq)<(max(3,ceil(.5*fps)) if keeper else 2):continue
            intervals.append([seq[0][0],seq[-1][0]+1])
            depths.extend(p[2] for p in seq)
            for a,b,kind in windows(seq,fps,keeper):
                first=a-seq[0][0]
                clip=describe(seq[first:first+b-a+1],result.frames,side,controls)
                if not keeper:
                    pair=measure(tr["frames"],symbol,a,b,fps)
                    if pair:clip["pair"]=pair
                passages.attach(clip,side)
                clips.append(dict(clip,kind=kind))
        if depths:
            p['position_review']=dict(symbol=symbol,basis='lobby and radar' if keeper else 'camera-checked segment',
                samples=len(depths),intervals=intervals,clips=clips,median_depth=round(median(depths),1),action_eligible=False)
            if not keeper:
                bridges=find(tr,bridge_context,symbol,points,result,boundaries)
                if bridges:p['position_review']['bridges']=bridges

    if bridge_context:
        from .marker_bridge import conflicts
        rejected=conflicts(tr,motion,log['players'])
        if rejected:
            for player in log['players']:
                pos=player.get('position_review') or {}
                if pos.get('bridges'):
                    pos['bridges']=[gap for gap in pos['bridges'] if id(gap) not in rejected]
