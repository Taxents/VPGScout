"""Review-only team exchanges. Never interpolate a ball position, name or possession duration."""
import math
from .contact_context import bouncing_approach


def _release(detail,segments,event,icons,before,after,owner,secondary):
    """A selected player may be hidden between an incoming pass and a visible outlet."""
    fps=detail['fps']
    ball=detail['ball']
    contacts=detail['contacts']
    t=event['last']
    ctx=event['context']
    if (len(before)<2 or len(after)<3 or len(ctx['nearby'])<2 or
            not ctx['prior_contacts'] or ctx['new_contacts']):return
    u=ctx['prior_contacts'][-1]
    if u not in owner or u in secondary or t-u>1.5*fps:return
    incoming=[i for i in range(u+1,t) if ball[i] and i not in secondary]
    if len(incoming)<2:return
    selected=icons[after[0]]
    def distance(i):return math.dist(ball[i][:2],selected[1:3])
    if (t-incoming[-1]>.6*fps or distance(incoming[-1])>1.25*selected[3]
            or distance(u)-distance(incoming[-1])<selected[3]):return
    v=next((i for i in range(t,min(len(ball),t+1+int(1.6*fps))) if contacts[i]),None)
    if (v is None or v in secondary or contacts[v]!=event['team'] or v+3>=len(ball)
            or segments[v+3]!=segments[u] or any(contacts[u+1:v]) or
            any(contacts[i] or i in secondary or not ball[i] for i in range(v+1,v+4))):return
    if not any(0<=v-i<=.8*fps and math.dist(icons[i][1:3],ball[v][:2])<=2.5*icons[i][3]
               for i in after):return
    steps=[math.dist(ball[i][:2],ball[i+1][:2]) for i in range(v,v+3)]
    length=math.dist(ball[v][:2],ball[v+3][:2])
    if max(steps)>8+420/fps or length<max(.93*sum(steps),48):return
    return dict(method='Possible outlet after a hidden touch',incoming=incoming,release=[v,v+1,v+2,v+3],
                previous_indicator=before,next_indicator=after)


def annotate(detail,segments,spans,events,tracks=(),disputed=()):
    fps=detail['fps']
    ball=detail['ball']
    secondary=set(detail.get('supplemental',[]))
    icons={i:m for i,_,m in detail.get('context',[]) if m}
    tags={i:m for i,*m in detail['active_tags']}
    owner={i:s for s in spans for i in s['samples']}
    linked={p['segment']:p for p in tracks if p.get('checked')}
    counts={side:dict(gains=0,losses=0,anonymous_gains=0,anonymous_losses=0) for side in ('HOME','AWAY')}
    used=set()
    for e in events:
        if not e['reason']:
            used.add((spans[e['before_span']]['last'],spans[e['after_span']]['first']))
    for e in events:
        ctx=e.get('context')
        if not ctx or e['reason'] not in ('Insufficient movement with the ball','Interrupted ball path'):continue
        a,b=e['first'],e['last']
        if segments[a]!=segments[b]:continue
        old,new=e['previous_team'],e['team']
        def indicators(source,side,start,end,close=False):
            hits=[]
            for i in range(max(0,start),min(len(ball),end+1)):
                m=source.get(i)
                if not m or m[0]!=side or segments[i]!=segments[b]:continue
                if close and (not ball[i] or i in secondary or
                        math.dist(ball[i][:2],m[1:3])>m[3]):continue
                hits.append(i)
            return hits
        before=indicators(icons,old,a-round(1.5*fps),a)
        after=indicators(icons,new,b,b+round(1.5*fps))
        left=ctx['prior_contacts']
        right=ctx['new_contacts']
        if not right:
            outlet=_release(detail,segments,e,icons,before,after,owner,secondary)
            if outlet:e['outlet']=outlet
            continue
        if len(left)<2 or len(right)<2:continue
        u,v=left[-1],right[0]
        if any(detail['contact_points'][i] and bouncing_approach(ball,segments,i,
               detail['contact_points'][i][2],fps) for i in (left[-2],u,v)):continue
        if (segments[u]!=segments[v] or (u,v) in used or u in secondary or v in secondary
                or u-left[-2]>.7*fps or right[1]-v>.9*fps or v-u>3.25*fps
                or any(detail['contacts'][u+1:v])):continue
        left=[i for i in left if u-i<=1.5*fps and i not in secondary]
        right=[i for i in right if i-v<=2*fps and i not in secondary]
        if len(left)<2 or len(right)<2:continue
        path=[i for i in range(u,v+1) if ball[i]]
        gaps=[j-i-1 for i,j in zip(path,path[1:])]
        if max(gaps)>1.25*fps or any(math.dist(ball[i][:2],ball[j][:2])>8+(j-i)*420/fps
                                     for i,j in zip(path,path[1:])):continue
        previous=indicators(tags,old,u-round(1.5*fps),min(v-1,a+round(.6*fps)),True)
        following=indicators(tags,new,b,b+round(1.5*fps),True)
        start=any(i in owner for i in left)
        end=any(i in owner for i in right)
        if (len(previous)>=2 and len(following)>=3 and min(following)-max(previous)<=1.5*fps
                and (start or end) and max(gaps)<=.5*fps and v-u<=1.5*fps
                and (any(abs(i-u)<=.6*fps for i in previous) or
                     (u in owner and len(left)>=4 and u-previous[-1]<=.85*fps
                      and all(j in owner and owner[j] is owner[u] for j in range(previous[-1]+1,u+1))))
                and any(abs(i-v)<=.8*fps for i in following)):
            reason='Active players near the ball on both sides'
            before,after=previous,following
        elif (e.get('occluded_exchange') and start and end and before and after
              and min(len(left),len(right))>=2 and len(left)+len(right)>=6):
            reason='Contested gap with control on both sides'
        elif (start and end and len(before)>=3 and len(after)>=3 and len(ctx['nearby'])>=2
              and before[-1]>=a-.5*fps and after[0]<=b+.5*fps and len(right)>=3
              and v-b<=1.25*fps and a-u<=1.75*fps and
              not any(m[0]==old for i,m in icons.items() if b<i<=v)):
            reason='Selection changes during a challenge'
        elif (start and end and v-u<=fps and max(gaps)<=.35*fps and u in owner
              and len(right)>=4 and right[1]-v<=.85*fps and after and before and ctx['nearby']):
            reason='Receiver continues after a short contact'
        else:continue
        used.add((u,v))
        support=dict(method=reason,last_contact=u,first_contact=v,missing_samples=sum(gaps),
                     previous_indicator=before,next_indicator=after,prior_contacts=left,new_contacts=right)
        for key,side,i in [('losses',old,u),('gains',new,v)]:
            actor=owner.get(i,{}).get('marker')
            if actor and i in actor['samples']:support[key]=actor
            # A contact can precede settled movement by one video sample.
            # Only credit it if the same checked camera track physically touches
            # the ball at both samples. No nearest-player or name fallback.
            if key=='gains' and i not in owner and i+1 in owner:
                adjacent=owner[i+1].get('marker',{})
                path=linked.get(adjacent.get('track'))
                if (path and adjacent.get('vpg_user_id') and owner[i+1]['team']==side
                        and i+1 in adjacent['samples'] and i in path['contacts']
                        and i+1 in path['contacts'] and segments[i]==segments[i+1]
                        and not any(w['symbol']==path['symbol'] and w['first']<=i<=w['last'] for w in disputed)):
                    support[key]=dict(adjacent,samples=[i,*adjacent['samples']],first_contact_check=i)
            counts[side][key]+=1
            if not support.get(key,{}).get('vpg_user_id'):counts[side]['anonymous_'+key]+=1
        e['sequence']=support
    return counts

