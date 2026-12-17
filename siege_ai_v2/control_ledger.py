"""Observed control, in camera time. Review evidence only, never VPG player statistics."""
from collections import Counter
import hashlib,json,math

from .contact_context import bouncing_approach

SIDES=('HOME','AWAY')


def observed(detail):
    fps=detail['fps']
    ball=detail['ball']
    contacts=detail['contacts']
    pts=detail['contact_points']
    live=detail['live']
    if fps<=0 or not len(ball)==len(contacts)==len(pts)==len(live):
        raise ValueError('Control timeline mismatch')
    cuts=set(detail['cuts'])
    stopped=set(detail['stationary'])
    states=[]
    segments=[]
    serial=0
    for i,ok in enumerate(live):
        if i in cuts or not ok or i in stopped:serial+=1
        segments.append(serial)
        states.append('excluded' if not ok else 'stationary' if i in stopped else
                      'missing' if not ball[i] else 'unsettled' if contacts[i] else 'unassigned')

    # A visible ball near a body can be in flight. Compare its displacement
    # relative to the feet across adjacent sightings in the same camera spell.
    spells=[]
    previous=-1
    for side,indices in detail['control_spans']:
        run=[]
        def finish():
            if len(run)<2:return
            # A ball passing behind or in front of a player can line up with
            # their boots briefly while continuing away along the depth axis.
            depth=[(ball[i][1]-pts[i][1])/pts[i][2] for i in run]
            if (len(run)<=max(3,round(.5*fps)) and max(depth)>.30
                    and max(depth)-min(depth)>.35):return
            if (detail.get('cue_version')==1 and (run[-1]-run[0])/fps<=.35
                    and bouncing_approach(ball,segments,run[0],pts[run[0]][2],fps)):return
            for i in run:states[i]=side
            spells.append(dict(team=side,first=run[0],last=run[-1],samples=list(run)))
        for i in indices:
            if (side not in SIDES or not previous<i<len(states) or contacts[i]!=side
                    or not ball[i] or states[i]!='unsettled'):
                raise ValueError('Invalid control samples')
            previous=i
            if not pts[i]:continue
            x,y,h=pts[i]
            if h<=0:raise ValueError('Invalid player size')
            dx,dy=(ball[i][0]-x)/h,(ball[i][1]-y)/h
            if abs(dy)>.38:continue
            if run:
                j=run[-1]
                a,b,r=pts[j]
                dt=(i-j)/fps
                delta=math.dist((dx,dy),((ball[j][0]-a)/r,(ball[j][1]-b)/r))
                # Do not stitch two close frames through a visible bounce,
                # deflection or tracker jump in the intervening samples.
                excursion=any(ball[t] and math.dist(ball[t][:2],
                    [ball[j][k]+(ball[i][k]-ball[j][k])*(t-j)/(i-j) for k in (0,1)])>.45*max(r,h)
                    for t in range(j+1,i))
                limit=.42 if i-j>1 else .22+dt*1.6
                if (segments[j]!=segments[i] or dt>.52 or delta>limit
                        or excursion or math.dist((a,b),(x,y))>max(r,h)*(.65+4*dt)):
                    finish()
                    run=[]
            run.append(i)
        finish()
    return states,segments,spells


def attribution(data,detail,spans):
    """Match repeated contacts to one uninterrupted camera track. Keep ambiguous outcomes anonymous."""
    tr=data.get('tracking')
    if not tr:return {}
    side=SIDES[tr['side']]
    eligible={p['symbol']:p for p in data.get('review_players',[]) if not p.get('tentative')}
    by_sample={i:path for path in data.get('camera_tracks',[]) for i in path['contacts']}
    out={}
    for n,span in enumerate(spans):
        if span['team']!=side:continue
        hits=[i for i in span['samples'] if i in by_sample]
        if len(hits)<2:continue
        path=by_sample[hits[0]]
        if any(by_sample[i] is not path for i in hits):continue
        k=path['symbol']
        actor=dict(symbol=k,track=path['segment'],samples=hits,basis='camera colour')
        # A nearby different colour, an invisible dot, or a gap is never a
        # substitute for observing the same radar colour and ball together.
        linked=[]
        conflict=False
        for i in hits:
            row=tr['frames'][i]
            points=[p for p in row['team'] if p[0]==k and p[4]>=.82]
            if not row.get('ball') or not points:continue
            if len(points)!=1 or math.dist(row['ball'],points[0][1:3])>10:
                conflict=True
            else:linked.append(points[0][3])
        if conflict or path.get('conflicts'):continue
        if any(w['symbol']==k and w['first']<=span['last'] and w['last']>=span['first']
               for w in data.get('disputed_tracks',[])):continue
        if k in eligible and len(linked)>=2 and len(set(linked))==1:
            actor.update(basis='camera and radar',vpg_user_id=eligible[k]['vpg_user_id'],
                         role=eligible[k]['role'],radar_segment=linked[0])
        elif k in eligible and path.get('checked'):
            checks=path['agreements']
            near=[i for i,_,_ in checks if min(abs(i-j) for j in hits)<=2*detail['fps']]
            if (len(near)>=2 and any(abs(i-j)<=detail['fps'] for i in near for j in hits)
                    and all(seg==checks[0][1] for seg in linked)):
                actor.update(basis='nearby position checks',vpg_user_id=eligible[k]['vpg_user_id'],
                             role=eligible[k]['role'],radar_segment=checks[0][1],checks=near)
        out[n]=actor
    return out


def path_break(ball,fps,left,right,start,end):
    """First failed continuity check, in source samples. Never use replay estimates."""
    if right!=left+1:return ('intervening control',start,end)
    if (end-start)/fps>1.85:return ('long interval',start,end)
    previous=None
    for i in range(start,end+1):
        if not ball[i]:continue
        if previous is not None:
            elapsed=(i-previous)/fps
            if elapsed>.55:return ('missing',previous,i)
            if math.dist(ball[previous][:2],ball[i][:2])>8+(i-previous)*420/fps:
                return ('jump',previous,i)
        previous=i
    return None


def interruptions(detail,ledger):
    result={}
    for e in ledger['events']:
        if e['reason']!='Interrupted ball path':continue
        a,b=e['before_span'],e['after_span']
        failure=path_break(detail['ball'],detail['fps'],a,b,
                           ledger['spans'][a]['last'],ledger['spans'][b]['first'])
        if failure:
            kind,i,j=failure
            result[e['event']]=dict(kind=kind,first=i,last=j)
    return result


def build(data,detail):
    if (data['match_id']!=detail['match_id'] or data['camera']['model']!=detail['model']
            or data['camera'].get('kit_basis') not in ('scoreboard','reviewed')
            or data['camera']['events']!=detail['changes']):
        raise ValueError('Unbound camera evidence')
    states,segments,spans=observed(detail)
    actors=attribution(data,detail,spans)
    for n,actor in actors.items():spans[n]['marker']=actor
    fps=detail['fps']
    ball=detail['ball']
    offset=detail['offset']
    supplemental=set(detail.get('supplemental',[]))
    owner={i:n for n,s in enumerate(spans) for i in s['samples']}
    spells={i:n for n,(_,times) in enumerate(detail['control_spans']) for i in times}
    events=[]
    totals={side:dict(gains=0,losses=0,anonymous_gains=0,anonymous_losses=0) for side in SIDES}
    seen=set()
    for idx,change in enumerate(detail['changes']):
        a=round(change['previous_s']*fps)
        b=round(change['timestamp_s']*fps)
        before,after=change['previous_team'],change['team']
        if (not 0<=a<b<len(states) or {before,after}!=set(SIDES)
                or abs(offset+b/fps-change['vod_s'])>.002):raise ValueError('Invalid change')
        event=dict(event=idx,previous_team=before,team=after,first=a,last=b,vod_s=change['vod_s'])
        events.append(event)
        # A teammate can overlap the passer at release. Extend the search
        # only within the original continuous spell with a visible ball.
        left=next((owner[i] for i in range(a,max(-1,a-round(.9*fps)-1),-1)
                   if states[i]==before and segments[i]==segments[a] and
                   (a-i<=.52*fps or (spells[i]==spells.get(a) and all(ball[i:a+1])))),None)
        right=next((owner[i] for i in range(b,min(len(states),b+round(.52*fps)+1))
                    if states[i]==after and segments[i]==segments[b]),None)
        if segments[a]!=segments[b]:
            event['reason']='Break in play or camera cut'
            continue
        # Some broadcasts retain an active-player indicator through a blocked
        # view. Prioritise these for review. Selection alone cannot establish
        # team control and never enters the gain/loss totals.
        markers=change.get('markers',[0,0])
        contacts=change.get('contacts',[0,0])
        if (min(markers)>=1 and max(markers)>=3 and sum(contacts)>0 and
                all(m>=3 or c>=3 for m,c in zip(markers,contacts))):
            event['indicator_samples']=markers
        if left is None or right is None:
            event['reason']='Insufficient movement with the ball'
            continue
        u,v=spans[left],spans[right]
        event.update(before_span=left,after_span=right)
        start,end=u['last'],v['first']
        if path_break(ball,fps,left,right,start,end):
            event['reason']='Interrupted ball path'
            continue
        primary=[sum(i not in supplemental for i in spell['samples']) for spell in (u,v)]
        if min(primary)<2 or max(primary)<3:
            event['reason']='Two brief contacts'
            continue
        if len(v['samples'])==2:
            last=v['last']
            if not any(ball[i] and segments[i]==segments[last]
                       for i in range(last+1,min(len(ball),last+1+int(.55*fps)))):
                event['reason']='Ball lost after brief contact'
                continue
        if (left,right) in seen:
            event['reason']='Already counted'
            continue
        seen.add((left,right))
        event.update(reason=None,release_s=round(offset+start/fps,3),recovery_s=round(offset+end/fps,3))
        for key,side,index,at in [('losses',before,left,start),('gains',after,right,end)]:
            actor=actors.get(index)
            if actor and at in actor['samples']:event[key]=actor
            totals[side][key]+=1
            if not event.get(key,{}).get('vpg_user_id'):totals[side]['anonymous_'+key]+=1
    from .contact_context import review
    review(detail,segments,spans,events)
    counts=Counter(states)
    result=dict(schema=1,status='review only',match_id=data['match_id'],vod=data['vod'],
        track_key=data.get('track_key'),model=detail['model'],fps=fps,start=offset,
        samples=dict(counts),seconds={s:round(n/fps,3) for s,n in counts.items()},
        totals=totals,spans=spans,events=events)
    if detail.get('cue_version')==1:
        from .sequence_control import annotate
        from .action_context import describe
        result['sequence_totals']=annotate(detail,segments,spans,events,
            data.get('camera_tracks',[]),data.get('disputed_tracks',[]))
        describe(data,detail,segments,spans,events)
    binding=[result,data.get('clubs'),data.get('players'),detail['changes']]
    result['control_key']=hashlib.sha256(json.dumps(binding,sort_keys=True,allow_nan=False,
        separators=(',',':')).encode()).hexdigest()
    return result

