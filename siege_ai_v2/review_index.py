"""Validate the exact timeline and identity revision before joining a match log to replay."""
from dataclasses import dataclass
from math import isfinite
from .roster_evidence import unique_members,member_on


@dataclass(frozen=True)
class Revision:
    fixture:int
    tracking:str
    control:str
    start:float
    fps:float
    samples:int

    @classmethod
    def from_report(cls,data):
        tr=data['tracking']
        return cls(data['match_id'],data['track_key'],data['control']['control_key'],
                   tr['start'],tr['fps'],len(tr['frames']))


def validate_positions(data,p,expected,bridge_context=None):
    position=p.get('position_review')
    if position is None:return
    tr=data['tracking']
    k=position['symbol']
    uid=p['uid']
    if (not uid or position.get('action_eligible') is not False or
            p['team']!=('HOME','AWAY')[tr['side']] or not k):
        raise ValueError('Unsafe position evidence')
    if position['basis']=='lobby and radar':
        from .position_review import keeper_anchor
        if keeper_anchor(data)!=(uid,k):raise ValueError('Unbound keeper')
    elif position['basis']=='camera-checked segment':
        matches=[a for a in data['review_players'] if a['symbol']==k and not a.get('tentative')]
        if len(matches)!=1 or matches[0]['vpg_user_id']!=uid:raise ValueError('Unbound marker')
    else:raise ValueError('Unknown position basis')
    if position.get('bridges'):
        from .marker_bridge import prepare,bridge
        context=bridge_context or prepare(data)
        motion=data.get('motion',{})
        if (not context or position['basis']!='camera-checked segment'
                or motion.get('track_key')!=expected.tracking or 'boundaries' not in motion):
            raise ValueError('Missing gap evidence')
        linked={i:tid for a,b,tid,_ in p['intervals'] if tid is not None for i in range(a,b)}
        boundaries=set(motion['boundaries'])
        prev=-1
        for row in position['bridges']:
            a,b=row['first'],row['last']
            if (a<prev or a not in linked or linked.get(b)!=linked[a] or any(i in linked for i in range(a+1,b))
                    or bridge(tr,context,k,a,b,boundaries)!=row):
                raise ValueError('Invalid camera continuation')
            prev=b
    cursor=0
    observed={}
    for start,end in position['intervals']:
        if not cursor<=start<end<=expected.samples:raise ValueError('Invalid position intervals')
        segment=None
        for i in range(start,end):
            markers=[m for m in tr['frames'][i]['team'] if m[0]==k]
            if len(markers)!=1 or markers[0][4]<.82:raise ValueError('Missing marker')
            if segment is not None and markers[0][3]!=segment:raise ValueError('Segment crossed')
            segment=markers[0][3]
            observed[i]=start
        cursor=end
    if len(observed)!=position['samples']:raise ValueError('Position coverage mismatch')
    for w in position['clips']:
        a,b=w['first'],w['last']
        if not a<b or a not in observed or observed.get(b)!=observed[a]:
            raise ValueError('Movement outside continuous evidence')
        if 'pair' in w:
            from .pair_movement import measure
            if (not w['pair'] or position['basis']!='camera-checked segment'
                    or w['pair']!=measure(tr['frames'],k,a,b,tr['fps'])):
                raise ValueError('Unbound opponent movement')


def review_index(data,log):
    expected=Revision.from_report(data)
    if (log['schema']!=1 or log['status']!='review only' or not expected.tracking or not expected.control
            or expected!=Revision(log['match_id'],log['track_key'],log['control_key'],
                                 log['start_s'],log['fps'],log['samples'])):
        raise ValueError('Replay revision mismatch')
    members=unique_members(data['players'])
    seen=set()
    assigned=set()
    actions={str(k):v for k,v in log['event_index'].items()}
    output=[]
    bridge_context=None
    for p in log['players']:
        uid=p['uid']
        member=member_on(members,p['team'],uid)
        if uid is not None:
            if not member or uid in seen or member['name']!=p['name']:raise ValueError('Invalid lineup member')
            seen.add(uid)
        cursor=observed=0
        for first,end,tid,state in p['intervals']:
            if first!=cursor or not first<end<=expected.samples:raise ValueError('Missing or overlapping coverage')
            if tid is not None:
                if not member or state not in ('unknown control','team control','opponent control'):
                    raise ValueError('Invalid linked state')
                observed+=end-first
            elif state not in ('unlinked','unavailable'):raise ValueError('Invalid missing state')
            cursor=end
        if cursor!=expected.samples or p['observed_samples']!=observed:
            raise ValueError('Incomplete player timeline')
        entries=[]
        for event in p['events']:
            if not member or str(event) not in actions or event in assigned:raise ValueError('Ambiguous review action')
            at,action=actions[str(event)]
            if not isfinite(at):raise ValueError('Invalid replay time')
            frame=round((at-expected.start)*expected.fps)
            if not 0<=frame<expected.samples:raise ValueError('Action outside replay')
            entries.append([frame,action,event])
            assigned.add(event)
        if (p.get('position_review') or {}).get('bridges') and bridge_context is None:
            from .marker_bridge import prepare
            bridge_context=prepare(data)
        validate_positions(data,p,expected,bridge_context)
        slots=[s for s in data.get('lobby',{}).get('slots',[]) if uid and s.get('uid')==uid
               and not s.get('conflict') and s.get('exact_reads',0)>=2 and member
               and member['side']==data['lobby'].get('side')]
        role=slots[0]['role'] if len(slots)==1 else None
        output.append(dict(p,events=entries,lobby_role=role))
    if bridge_context:
        from .marker_bridge import conflicts
        if conflicts(data['tracking'],data['motion'],output):
            raise ValueError('Overlapping camera estimates')
    if seen!=set(members) or len(output)!=len(data['players']):raise ValueError('Incomplete match roster')
    return dict(players=output,control_key=expected.control,track_key=expected.tracking)


def attach(data,log):
    """Keep raw cue records for audit. Restrict player shortcuts to linked contacts."""
    index=review_index(data,log)
    allowed={c['event']:{key:(c.get(field) or {}).get('candidate_uid')
             for key,field in (('gains','recovery'),('losses','last_control'))} for c in log['changes']}
    index['contacts']=allowed
    if 'contact_links' in log:
        from .contact_revision import basis
        index['revision_source']=basis(log)
    for p in data.get('review_players',[]):
        uid=p['vpg_user_id']
        for key,ids in p.get('exchanges',{}).items():
            p['exchanges'][key]=[i for i in ids if uid and allowed.get(i,{}).get(key)==uid]
        clips=[]
        for clip in p.get('clips',[]):
            key={'possible recovery':'gains','last control before loss':'losses'}.get(clip['kind'])
            if key and (not uid or allowed.get(clip.get('event'),{}).get(key)!=uid):continue
            clips.append(clip)
        p['clips']=clips
    if 'lane_review' in log:
        routes=log['lane_review']
        if (routes['match_id']!=data['match_id'] or routes['control_key']!=index['control_key']
                or routes['track_key']!=index['track_key'] or routes['action_eligible'] is not False):
            raise ValueError('Different lane review')
        index['lanes']=routes
    if 'runner_review' in log:
        from .runner_review import validate
        validate(data,log,log['runner_review'])
        index['runners']=log['runner_review']
    data['player_log']=index
