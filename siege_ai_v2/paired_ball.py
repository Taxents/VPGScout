"""Resolve HUD overlaps with off-cycle peaks and projected camera observations."""
from .replay_motion import between, distance
from .ball_timeline import boundaries_for
from .camera_pitch import aligned, calibration, transform


def views(data,detail,other):
    # Exclude orange from the fit. A ball on top of a triangle can be classified
    # as that teammate, and must never help to fit its own camera position.
    marked=aligned(data)
    model=calibration(data,marked)
    out={}
    for i,ball in enumerate(detail['ball']):
        if not ball or ball[2]<.65:continue
        fn=transform([p for p in marked.get(i,()) if p[-1]!=8],model)
        a=fn and fn(*ball[:2])
        b=other.get(i)
        if a and b and distance(a,b)>1.5:continue
        if a or b:out[i]=between(a,b,.5) if a and b else list(a or b)
    return out


def peaks(row,team):
    orange=[p for p in team if p[0]==8 and p[4]>=.75]
    out=[]
    for q in row.tolist():
        x,y,circle,triangle,ball,ring,color,score,_,_,blue,green,red=q
        if ball>=100:
            out.append((x,y,ball))
        elif (color==8 and score>=65 and red>=139 and red-blue>=10 and red-green>=6
              and len(orange)==1 and distance(orange[0][1:3],q)>5):
            out.append((x,y,0))
    return out


def choose(early,projected,blocked):
    # Only use the early reads on either side of the normal sample. Reject
    # ambiguity and paths with a strong competing detection in either read.
    result={}
    for i,p in projected.items():
        if i+1>=len(early) or i in blocked or i+1 in blocked:continue
        matches=[]
        for a in early[i]:
            for b in early[i+1]:
                if distance(a,b)>7.1:continue
                mid=between(a[:2],b[:2],.5)
                if distance(mid,p)>1.55:continue
                if any(q[2]>=220 and distance(q,r)>3 for j,r in ((i,a),(i+1,b)) for q in early[j]):continue
                if not min(a[2],b[2]) and distance(a,b)>3.6:continue
                matches.append((mid,a,b))
        if len(matches)==1:result[i]=matches[0]
    accepted={}
    for i,(p,a,b) in result.items():
        # Require consecutive agreeing estimates sharing an actual source peak.
        prev=result.get(i-1)
        nxt=result.get(i+1)
        if not ((prev and prev[2]==a) or (nxt and nxt[1]==b)):continue
        accepted[i]=p
    return accepted


def candidates(data,detail,rows,other,layer):
    tr=data['tracking']
    frames=tr['frames']
    if (len(rows)!=2*len(frames) or len(detail['ball'])!=len(frames) or
        detail['fps']!=6 or tr['fps']!=6 or tr['start']!=detail['offset'] or
        layer.get('analysis_eligible') is not False or not data['track_key'] or
        layer.get('track_key')!=data['track_key'] or detail['match_id']!=data['match_id']
        or detail['model']!=data['camera']['model']):
        raise ValueError('Unbound paired ball evidence')
    projected=views(data,detail,other)
    blocked=boundaries_for(detail)|set(layer['boundaries'])
    early=[peaks(rows[2*i],f['team']) for i,f in enumerate(frames)]
    return choose(early,projected,blocked)


def continuous(result,anchors,projected,blocked,stops):
    """Bridge a short hole only with camera agreement and stable velocity."""
    combined={**anchors,**result}
    added={}
    ordered=sorted(combined)
    for a,b in zip(ordered,ordered[1:]):
        if not 2<=b-a<=3 or a-1 not in combined or b+1 not in combined:continue
        if any(t in blocked or t in stops for t in range(a-1,b+2)):continue
        p,q=combined[a],combined[b]
        if distance(p,q)>6*(b-a):continue
        if distance(combined[a-1],between(p,q,-1/(b-a)))>1.3:continue
        if distance(combined[b+1],between(q,p,-1/(b-a)))>1.3:continue
        pending={i:between(p,q,(i-a)/(b-a)) for i in range(a+1,b)}
        if all(i in projected and distance(projected[i],xy)<1.25 for i,xy in pending.items()):
            added.update(pending)
    combined.update(added)
    hidden={}
    for i in sorted(result):
        if i-1 in result:continue
        j=i
        while j in result:j+=1
        if j-i<4 and (i-1 not in combined or i in blocked) and (j not in combined or j in blocked):
            for t in range(i,j):hidden[t]=result.pop(t)
    return added,hidden


def supplement(data,detail,rows,other,layer):
    estimates=candidates(data,detail,rows,other,layer)
    frames=data['tracking']['frames']
    result={}
    conflicts=layer.setdefault('ball_conflicts',{})
    disputes={}
    for i,p in estimates.items():
        raw=frames[i]['ball']
        if not raw or i in conflicts or distance(raw,p)<12 or not 0<i<len(frames)-1:continue
        if frames[i-1]['ball'] or frames[i+1]['ball']:continue
        # The regular sample must also have a distinct, weaker ball candidate.
        if not any(q[4]>=100 and distance(q,p)<1.25 for q in rows[2*i+1].tolist()):continue
        if any(distance(q,p)>1.3+6.5*abs(j-i) for j in (i-2,i+2) if 0<=j<len(frames)
               if (q:=frames[j]['ball'])):continue
        conflicts[i]=p
        disputes[i]=round(distance(raw,p),2)
    layer['paired_ball_conflicts']=disputes
    for i,p in estimates.items():
        if frames[i]['ball'] or layer['fills'].get(i,{}).get('ball'):continue
        if any(distance(q,p)>7.6 for j in (i-1,i+1) if 0<=j<len(frames)
               if (q:=conflicts.get(j) or frames[j]['ball'] or layer['fills'].get(j,{}).get('ball'))):continue
        result[i]=p
    anchors={i:p for i,f in enumerate(frames)
             if (p:=conflicts.get(i) or f['ball'] or layer['fills'].get(i,{}).get('ball'))}
    added,hidden=continuous(result,anchors,views(data,detail,other),
                            boundaries_for(detail)|set(layer['boundaries']),set(layer['ball_stops']))
    layer['withheld_ball_flashes']=hidden
    result.update(added)
    for i,p in result.items():
        layer['fills'].setdefault(i,dict(team=[],other=[]))['ball']=p
        if i in added:
            layer['spans'].append(dict(kind='ball',key=0,left=i,right=i,method='camera and stable flight',
                                       flank_checked=True))
            continue
        layer['spans'].append(dict(kind='ball',key=0,left=i,right=i,method='camera and paired radar',
                                   ticks=[2*i,2*i+2],hz=12,flank_checked=True))
    layer['counts']['ball']=layer['counts'].get('ball',0)+len(result)
    layer['paired_ball_samples']=len(result)
    return result

