"""Directional runs of visible radar symbols. No identity, control or attack-direction inference."""
import math
from statistics import median


def movement_windows(frames, fps, symbols, cuts=()):
    """Select non-overlapping two-second examples. Units are normalized radar axes."""
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError('Invalid sample rate')
    width=round(2*fps)
    if width<6:
        return []
    # Keep one high confidence observation per colour. Do not bridge a missing
    # context, a new track segment, or a shot boundary.
    cuts=set(cuts)
    rows=[]
    for f in frames:
        team={k:(x,y,seg) for k,x,y,seg,q in f['team'] if q>=.8}
        rows.append(team if len(team)>=5 else {})
    output=[]
    for k in sorted(set(symbols)):
        candidates=[]
        for start in range(len(rows)-width):
            end=start+width
            if k not in rows[start] or k not in rows[end]:
                continue
            x,y,seg=rows[start][k]
            u,v,last=rows[end][k]
            if seg!=last or math.hypot(u-x,v-y)<20:
                continue
            if any(j in cuts or not rows[j] for j in range(start+1,end+1)):
                continue
            points=[(i,*rows[i][k]) for i in range(start,end+1) if k in rows[i]]
            if len(points)<.8*(width+1) or any(t[3]!=seg for t in points):
                continue
            travel=0
            for (i,a,b,_),(j,c,d,_) in zip(points,points[1:]):
                dt=(j-i)/fps
                distance=math.hypot(a-c,b-d)
                if dt>.36 or distance>2+dt*21:
                    break
                travel+=distance
            else:
                displacement=math.hypot(u-x,v-y)
                if displacement<.83*travel:
                    continue
                peers=[rows[end][n][0]-a for n,(a,b,s) in rows[start].items()
                       if n!=k and n in rows[end] and rows[end][n][2]==s]
                if len(peers)<4:
                    continue
                # Radar rectangle has a 194 x 106 pitch. Never convert to sprint
                # speeds, physical distance, or attack direction on a side change.
                candidates.append((displacement,dict(symbol=k,start=start,end=end,segment=seg,
                    length_pct=round(100*(u-x)/194,1),width_pct=round(100*(v-y)/106,1),
                    team_length_pct=round(100*median(peers)/194,1),peers=len(peers),samples=len(points))))
        occupied=set()
        for _,window in sorted(candidates,key=lambda item:-item[0]):
            indices=range(window['start'],window['end']+1)
            if occupied.isdisjoint(indices):
                occupied.update(indices)
                output.append(window)
    return sorted(output,key=lambda w:(w['start'],w['symbol']))


def keeper_direction(tracking,rows):
    keepers=[s for s in tracking['slots'] if s['role']=='GK' and s.get('symbol')
             and s.get('margin',0)>=4 and s.get('clear',0)>=2]
    gk=keepers[0]['symbol'] if len(keepers)==1 else None
    keep=[]
    for row in rows:
        pts=[(x,y,seg) for sym,x,y,seg,q in row['team'] if sym==gk and q>=.9]
        if len(pts)==1:keep.append(pts[0])
    if len(keep)>=max(3,math.ceil(.4*len(rows))) and len({seg for _,_,seg in keep})==1:
        # One marker consistently on the same end, close to the goal mouth.
        signs={1 if x<=51 else -1 if x>=171 else 0 for x,y,_ in keep}
        if len(signs)==1 and 0 not in signs and all(abs(y-64)<=32 for x,y,_ in keep):
            direction=signs.pop()
            return direction,len(keep)
    return None,0


def describe(tracking,contacts=None):
    """Add local context to selected windows. No possession, name or coaching judgements."""
    frames=tracking['frames']
    if contacts is not None and len(contacts)!=len(frames):raise ValueError('Contact timeline mismatch')
    own=('HOME','AWAY')[tracking['side']]
    for w in tracking['movement']:
        a,b,k=w['start'],w['end'],w['symbol']
        rows=frames[a:b+1]
        tags=[]
        ctx=dict(tags=tags)
        w['context']=ctx
        direction,count=keeper_direction(tracking,rows)
        if direction is not None:
            gain=round(direction*w['length_pct'],1)
            relative=round(direction*(w['length_pct']-w['team_length_pct']),1)
            ctx.update(advance=gain,relative=relative,keeper_samples=count)
            if gain>=8:tags.append('Forward')
            if gain<=-8:tags.append('Drop')
            if gain>=8 and relative>=6:tags.append('Ahead of the group')
            if gain<=-8 and relative<=-6:tags.append('Deeper than the group')
        endpoints=[]
        for row in (rows[0],rows[-1]):
            points=[(x,y) for sym,x,y,seg,q in row['team'] if sym==k and seg==w['segment'] and q>=.8]
            if len(points)==1:endpoints.append(points[0])
        if len(endpoints)==2:
            width=round(100*(abs(endpoints[1][1]-64)-abs(endpoints[0][1]-64))/106,1)
            ctx['outward']=width
            if width>=10:tags.append('Wider')
            if width<=-10:tags.append('Inside')
        if contacts is not None:
            hits=[t for t in contacts[a:b+1] if t]
            if len(set(hits))==1 and hits[0] in ('HOME','AWAY') and len(hits)>=max(3,math.ceil(.25*len(rows))):
                label='Team contact' if hits[0]==own else 'Opponent contact'
                ctx.update(contact=label,contact_samples=len(hits))
                tags.append(label)



def transition_evidence(tracking,events,cuts):
    """One second either side of each proposed switch, restricted to visible roles."""
    fps=tracking['fps']
    frames=tracking['frames']
    span=round(fps)
    if span<3:return []
    cuts=set(cuts)
    slots={s['symbol']:s for s in tracking['slots'] if s.get('symbol')}
    centers=[round(event['timestamp_s']*fps) for event in events]
    output=[]
    for index,i in enumerate(centers):
        a,b=i-span,i+span
        if a<0 or b>=len(frames) or any(t in cuts for t in range(a+1,b+1)):continue
        if any(a<=j<=b for n,j in enumerate(centers) if n!=index):continue
        paths=[]
        for k,slot in slots.items():
            observations=[]
            for t in range(a,b+1):
                points=[(t,x,y,seg) for sym,x,y,seg,q in frames[t]['team'] if sym==k and q>=.82]
                if len(points)==1:observations.append(points[0])
            if len(observations)<.8*(b-a+1) or len({p[3] for p in observations})!=1:continue
            if any(j-t>fps*.36 or math.hypot(u-x,v-y)>2+21*(j-t)/fps
                   for (t,x,y,_),(j,u,v,_) in zip(observations,observations[1:])):continue
            known={p[0]:p[1:3] for p in observations}
            if not {a,i,b}.issubset(known):continue
            paths.append(dict(symbol=k,role=slot['role'],segment=observations[0][3],samples=len(known),
                              points=[known[a],known[i],known[b]]))
        if len(paths)<4:continue
        item=dict(event=index,start=a,center=i,end=b,paths=paths)
        direction,_=keeper_direction(tracking,frames[a:b+1])
        if direction is not None:
            for path in paths:
                p,q,r=path['points']
                path['before']=round(100*(q[0]-p[0])*direction/194,1)
                path['after']=round(100*(r[0]-q[0])*direction/194,1)
        output.append(item)
    return output

