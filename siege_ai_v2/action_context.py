"""Observed contact timing and role responses. No imputed passes, possession seconds or intent."""
import math
from statistics import median
from .movement import keeper_direction


def _next_control(detail,segments,span,nxt):
    """Describe the next visible spell without assuming it was a completed pass."""
    fps=detail['fps']
    a,b=span['last'],nxt['first']
    if b-a>2.5*fps or segments[a]!=segments[b]:return
    ball=detail['ball']
    seen=[i for i in range(a,b+1) if ball[i]]
    if any(math.dist(ball[i][:2],ball[j][:2])>8+(j-i)*420/fps for i,j in zip(seen,seen[1:])):return
    if max(j-i-1 for i,j in zip(seen,seen[1:]))>.55*fps:return
    # Mark intervening touches explicitly, including ones from the same team.
    return dict(first=b,team=nxt['team'],delay_s=round((b-a)/fps,3),missing=b-a+1-len(seen),
                intervening=[[i,detail['contacts'][i]] for i in range(a+1,b) if detail['contacts'][i]])


def _paths(data,a,b):
    tr=data.get('tracking')
    if not tr or tr.get('opening_mode')=='triangles' or b>=len(tr['frames']):return []
    frames=tr['frames'][a:b+1]
    direction,checks=keeper_direction(tr,frames)
    if direction is None:return []
    output=[]
    for p in data.get('review_players',[]):
        if p.get('tentative') or p['role']=='GK':continue
        if any(w['first']<=b and w['last']>=a for w in p.get('disputed',[])):continue
        k=p['symbol']
        points=[]
        for i,row in enumerate(frames,a):
            found=[pt for pt in row['team'] if pt[0]==k]
            if len(found)==1 and found[0][4]>=.82:
                _,x,y,seg,_=found[0]
                points.append([i,x,y,seg])
        if (len(points)<.8*len(frames) or points[0][0]!=a or points[-1][0]!=b
                or len({pt[3] for pt in points})!=1):continue
        if any((j-i)/tr['fps']>.36 or math.dist((x,y),(u,v))>2+21*(j-i)/tr['fps']
                for (i,x,y,_),(j,u,v,_) in zip(points,points[1:])):continue
        _,x,y,seg=points[0]
        _,u,v,_=points[-1]
        output.append(dict(vpg_user_id=p['vpg_user_id'],role=p['role'],symbol=k,segment=seg,
            first=a,last=b,samples=[i for i,*_ in points],keeper_samples=checks,
            advance=round(direction*100*(u-x)/194,1),outward=round(100*(abs(v-64)-abs(y-64))/106,1)))
    if len(output)>=5:
        for p in output:
            peers=[r['advance'] for r in output if r is not p]
            p.update(relative=round(p['advance']-median(peers),1),peers=len(peers))
    return output


def describe(data,detail,segments,spans,events):
    fps=detail['fps']
    owner={i:s for s in spans for i in s['samples']}
    for n,span in enumerate(spans):
        span['elapsed_s']=round((span['last']-span['first'])/fps,3)
        if n+1<len(spans):
            nxt=_next_control(detail,segments,span,spans[n+1])
            if nxt:span['next_control']=nxt
    tr=data.get('tracking')
    if tr and (tr['fps']!=fps or tr['start']!=detail['offset'] or len(tr['frames'])!=len(segments)):
        raise ValueError('Different response timeline')
    for n,event in enumerate(events):
        if event['reason'] and not event.get('sequence'):continue
        seq=event.get('sequence')
        t=seq['first_contact'] if seq else spans[event['after_span']]['first']
        # Withhold reactions if a second proposal intervenes, even if it is unresolved.
        stop=min(len(segments),events[n+1]['first'] if n+1<len(events) else len(segments))
        if t in owner and owner[t]['team']==event['team']:
            spell=owner[t]
            event['control_samples']=len(spell['samples'])
            if spell.get('next_control'):event['next_control']=spell['next_control']
        if not tr:continue
        for seconds in (2,1):
            end=t+round(seconds*fps)
            if (end>=stop or segments[t]!=segments[end] or end-t<3 or
                    any(i in owner and owner[i]['team']!=event['team'] for i in range(t,end+1))):continue
            paths=_paths(data,t,end)
            if len(paths)>=3:
                event['response']=dict(seconds=round((end-t)/fps,2),paths=paths,
                    phase='possible win' if event['team']==('HOME','AWAY')[tr['side']] else 'possible loss')
                break


def response_clips(by_id,event,ledger):
    response=event.get('response')
    if not response:return
    for p in response['paths']:
        player=by_id.get(p['vpg_user_id'])
        if not player or p['symbol']!=player['symbol']:continue
        def describe(value,positive,negative):
            return f'{abs(value):g}% '+(positive if value>=0 else negative)
        tags=[f"{response['seconds']:g} s after "+response['phase'],
              describe(p['advance'],'forward','back')+' by pitch length',
              describe(p['outward'],'wider','inside')+' by pitch width']
        if 'relative' in p:
            tags.append(describe(p['relative'],'further forward','further back')+
                        f" than the median shift of {p['peers']} others")
        player['clips'].append(dict(kind='team response',first=p['first'],last=p['last'],
            segment=p['segment'],samples=len(p['samples']),event=event['event'],tags=tags,
            vod_s=round(ledger['start']+p['first']/ledger['fps'],3)))

