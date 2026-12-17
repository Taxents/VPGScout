"""Cross-check launch proposals with sustained control before computing player statistics."""
from collections import Counter
import math
import json

PASS_TYPES={'PASS','LINE_BREAKING_PASS'}


def audit(events,spells,contacts=None,fps=None):
    """Return one decision per input event. Candidate IDs may be renumbered on export."""
    decisions=[None]*len(events)
    if contacts is not None and (not fps or not math.isfinite(fps) or fps<1):
        raise ValueError('Missing camera timebase')
    counts=Counter()
    # Use adjacent controls in one live segment. Do not skip over a third
    # participant or link two independently reacquired pieces of footage.
    transitions=[(a,b) for a,b in zip(spells,spells[1:])
                 if a['segment']==b['segment'] and 0<=b['timestamp_s']-a['end_s']<=2.2
                 and (a['team'],a['track'])!=(b['team'],b['track'])]
    used=set()
    interceptions=[]
    for i,e in enumerate(events):
        if e['action']=='INTERCEPTION':
            interceptions.append(i)
            decisions[i]='unpaired interception'
    for i,e in enumerate(events):
        if e.get('category') not in PASS_TYPES:continue
        outcome=e.get('outcome')
        t=e['timestamp_s']
        if outcome not in ('COMPLETE','INTERCEPTED') or not e.get('receiver_username'):
            decisions[i]='unknown destination'
            continue
        options=[]
        for j,(a,b) in enumerate(transitions):
            if j in used or a['team']!=e['team'] or a['track']!=e['track_id']:continue
            if a['player']!=e['player_username'] or b['player']!=e['receiver_username']:continue
            if (a['team']==b['team'])!=(outcome=='COMPLETE'):continue
            if not (a['timestamp_s']<=t+.001 and -.35<=t-a['end_s']<=.5 and 0<b['timestamp_s']-t<=2.4):continue
            if math.dist(e['start_xy'],a['end_xy'])>7 or math.dist(e['end_xy'],b['start_xy'])>7:continue
            options.append((j,b))
        if len(options)!=1:
            decisions[i]='ambiguous controls' if options else 'unsupported endpoints'
            continue
        j,b=options[0]
        if contacts is not None:
            # Compare the sides at the observed release and reception. Do not
            # reuse the same sample as evidence for both ends of a short pass.
            a=transitions[j][0]
            i0=round(t*fps)
            i1=round(b['timestamp_s']*fps)
            begin=max(0,round(max(t-.5,a['timestamp_s'])*fps))
            finish=min(len(contacts),round(min(b['end_s'],b['timestamp_s']+.5)*fps)+1)
            before=contacts[begin:i0+1]
            after=contacts[max(i0+1,i1-round(.33*fps)):finish]
            if before.count(a['team'])<2 or after.count(b['team'])<2:
                decisions[i]='insufficient camera contacts'
                continue
        if outcome=='INTERCEPTED':
            pairs=[k for k in interceptions if decisions[k] and events[k]['team']==b['team']
                   and events[k]['player_username']==b['player'] and events[k]['track_id']==b['track']
                   and 0<events[k]['timestamp_s']-t<=2.25
                   and abs(events[k]['timestamp_s']-b['timestamp_s'])<=.5
                   and math.dist(events[k]['start_xy'],e['end_xy'])<=.25]
            if len(pairs)!=1:
                decisions[i]='unpaired turnover'
                continue
            decisions[pairs[0]]=None
        used.add(j)
    for e,reason in zip(events,decisions):
        if e.get('category') in PASS_TYPES or e['action']=='INTERCEPTION':
            counts[reason or ('supported '+e['outcome'].lower())]+=1
    return decisions,dict(counts)


def reconcile(events,spells,contacts=None,fps=None):
    rows=[e.to_dict() for e in events]
    reasons,counts=audit(rows,spells,contacts,fps)
    kept=[e for e,r in zip(events,reasons) if not r]
    held=[dict(e,review_reason=r) for e,r in zip(rows,reasons) if r]
    return kept,held,counts


def filter_actions(events,spells,coverage,folder,match_id,run_id,offset,fps,frame_count):
    """Keep held evidence available for review without passing it to aggregation."""
    contacts=None
    status=coverage.get('camera_control',{})
    if status.get('status')=='review only':
        camera=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))
        if (camera['match_id']!=match_id or camera['fps']!=fps or
                camera['model']!=status['model'] or camera['offset']!=offset or
                len(camera['contacts'])!=frame_count):
            raise ValueError('Camera control timeline mismatch')
        contacts=camera['contacts']
    kept,held,counts=reconcile(events,spells,contacts,fps)
    coverage['pass_camera_check']=contacts is not None
    coverage['pass_checks']=counts
    pending=folder/'pass-proposals.partial'
    payload=dict(match_id=match_id,run_id=run_id,status='review only',offset=offset,
                 checks=counts,proposals=held)
    pending.write_text(json.dumps(payload,default=lambda v:v.item(),allow_nan=False),encoding='utf8')
    pending.replace(folder/'pass-proposals.json')
    return kept


if __name__=='__main__':
    from .ball_data import read
    from .baseline import LAB,save
    analysis={}
    for name in ('gpu-camera','gpu-student'):
        d=read(name+'/match_analysis.json')
        if d['source']['match_id']!=1653934:raise ValueError('Different fixture')
        spells=d['possession']['control_spells']
        events=d['events']
        camera=read(name+'/camera-control.json')
        if camera['match_id']!=1653934 or camera['fps']!=d['fps'] or len(camera['contacts'])!=len(d['frames']):
            raise ValueError('Different camera timeline')
        first,initial=audit(events,spells)
        reasons,checks=audit(events,spells,camera['contacts'],camera['fps'])
        analysis[name]=dict(controls=len(spells),events=len(events),passes=sum(
            e['category'] in PASS_TYPES for e in events),interceptions=sum(
            e['action']=='INTERCEPTION' for e in events),control_only=initial,checks=checks,
            review=[dict(s=e['timestamp_s'],team=e['team'],outcome=e['outcome'],held=reason)
                    for e,r,reason in zip(events,first,reasons) if not r and e['category'] in PASS_TYPES],
            supported=[dict(s=e['timestamp_s'],team=e['team'],action=e['action'],outcome=e['outcome'])
                       for e,r in zip(events,reasons) if not r and (e['category'] in PASS_TYPES or e['action']=='INTERCEPTION')])
        print(name,checks)
    analysis.update(match_id=1653934,files=[f['sha256'] for f in read('pilot.json')['files']])
    save(LAB/'pass-audit.json',analysis)
