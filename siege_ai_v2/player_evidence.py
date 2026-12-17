"""Link evidence intervals to fixture participants for review, separately from statistics."""
from collections import Counter,defaultdict
from .movement import keeper_direction


def zone_samples(tr):
    """3 pitch thirds by 5 channels, always facing the opposing goal to the right."""
    frames=tr['frames']
    slots=[s for s in tr['slots'] if s['role']=='GK' and s.get('symbol')]
    if len(slots)!=1:return {}
    keeper=slots[0]['symbol']
    out=defaultdict(list)
    span=max(3,round(tr['fps']))
    for a in range(0,len(frames),span):
        block=frames[a:a+span]
        direction,_=keeper_direction(tr,block)
        if not direction:continue
        for i,row in enumerate(block,a):
            high=[p for p in row['team'] if p[4]>=.9]
            if len(high)<5 or len({p[0] for p in high})!=len(high):continue
            # Do not extend an orientation into unobserved frames.
            if not any(k==keeper for k,*_ in high):continue
            for k,x,y,seg,q in high:
                if not 13<=x<=210 or not 11<=y<=116:continue
                depth=x-14 if direction==1 else 208-x
                width=y-11 if direction==1 else 117-y
                cell=min(4,max(0,int(5*width/106)))*3+min(2,max(0,int(3*depth/194)))
                ball=row.get('ball')
                delta=direction*(x-ball[0]) if ball else None
                out[k].append((i,seg,cell,delta))
    return out


def distribution(samples,observed):
    cells=[[] for _ in range(15)]
    ahead=behind=level=0
    for i,seg,cell,delta in samples:
        if seg not in observed:continue
        cells[cell].append(i)
        if delta is not None:
            if delta>10:ahead+=1
            elif delta< -10:behind+=1
            else:level+=1
    return dict(cells=cells,total=sum(map(len,cells)),ahead=ahead,behind=behind,level=level)


def phase_zones(players,ledger,tracking):
    """Join oriented sightings to observed team control at the exact same sample."""
    if not tracking or not players:return
    if tracking['fps']!=ledger['fps'] or tracking['start']!=ledger['start']:
        raise ValueError('Different control and tracking timelines')
    own=('HOME','AWAY')[tracking['side']]
    samples={}
    for span in ledger['spans']:
        for i in span['samples']:
            if i in samples or not 0<=i<len(tracking['frames']) or span['team'] not in ('HOME','AWAY'):
                raise ValueError('Invalid team control sample')
            samples[i]='team' if span['team']==own else 'opponent'
    # Segment and confidence checks already applied by timeline(). Exclude
    # ambiguous and occluded samples, even inside a longer control spell.
    raw=zone_samples(tracking)
    for player in players:
        kept={i for cell in player['zones']['cells'] for i in cell}
        groups={'team':[],'opponent':[]}
        for row in raw.get(player['symbol'],[]):
            i,seg,cell,delta=row
            if i in kept and i in samples:groups[samples[i]].append(row)
        player['phase_zones']={key:distribution(rows,{r[1] for r in rows})
                               for key,rows in groups.items()}


def add_controls(players,ledger,tracking=None):
    phase_zones(players,ledger,tracking)
    by_id={p['vpg_user_id']:p for p in players if not p.get('tentative')}
    for span in ledger['spans']:
        marker=span.get('marker',{})
        if marker.get('vpg_user_id') not in by_id:continue
        player=by_id[marker['vpg_user_id']]
        times=marker['samples']
        tags=[marker['basis']]
        if 'elapsed_s' in span:
            elapsed=(times[-1]-times[0])/ledger['fps']
            tags.append(f'{elapsed:.2f} s between first and last linked touches')
            nxt=span.get('next_control')
            if nxt and times[-1]==span['last']:
                who='same team' if nxt['team']==span['team'] else 'opponent'
                tags.append(f"Next observed control by {who} after {nxt['delay_s']:g} s")
                if nxt['intervening'] or nxt['missing']:tags.append('Gap or intervening contact')
        nearby=dict(span.get('nearby_opponents',[]))
        measured=[nearby[i] for i in times if i in nearby]
        if measured:
            tags.append(f'Opponent nearby in {sum(v>0 for v in measured)} of {len(measured)} measured samples')
        player['clips'].append(dict(kind='possible control',first=times[0],last=times[-1],
            samples=len(times),segment=marker['track'],tags=tags,
            vod_s=round(ledger['start']+times[0]/ledger['fps'],3)))
    if 'sequence_totals' in ledger:
        for player in by_id.values():
            player['exchanges']={k:[] for k in ('gains','losses')}
        from .action_context import response_clips
        for event in ledger['events']:
            response_clips(by_id,event,ledger)
            source=event.get('sequence') if event['reason'] else event
            if not source:continue
            for key,kind in [('gains','possible recovery'),('losses','last control before loss')]:
                actor=source.get(key,{})
                player=by_id.get(actor.get('vpg_user_id'))
                if not player or player['symbol']!=actor['symbol']:continue
                player['exchanges'][key].append(event['event'])
                left=source.get('last_contact',event['first'])
                right=source.get('first_contact',event['last'])
                player['clips'].append(dict(kind=kind,first=min(left,actor['samples'][0]),
                    last=max(right,actor['samples'][-1]),samples=len(actor['samples']),segment=actor['track'],
                    event=event['event'],vod_s=event['vod_s'],
                    tags=[source.get('method','Movement with the ball'),actor['basis'],'Review only']))
    for player in players:player['clips'].sort(key=lambda c:c['first'])


def timeline(data):
    tr=data['tracking']
    people={p['uid']:p for p in data['players']}
    if len(people)!=len(data['players']):raise ValueError('Non-unique fixture roster')
    out=dict(schema=1,match_id=data['match_id'],vod=data['vod'],track_key=data['track_key'],
        status='review only',fps=tr['fps'],start=tr['start'],players=[])
    unique=Counter(s.get('symbol') for s in tr['slots'])
    if tr.get('opening_mode')=='triangles':return out
    def candidate(slot):
        return slot.get('uid') or slot.get('visual_candidate',{}).get('uid')
    ids=Counter(candidate(s) for s in tr['slots'])
    zones=zone_samples(tr)
    for slot in tr['slots']:
        uid=candidate(slot)
        visual=slot.get('visual_candidate')
        k=slot.get('symbol')
        if not uid or not k or ids[uid]!=1 or unique[k]!=1:continue
        if people.get(uid,{}).get('side')!=tr['side']:raise ValueError('Out-of-side lobby name')
        checks=[c for c in data.get('kickoff_checks',[]) if c['symbol']==k and c['role']==slot['role']]
        extra=slot.get('clear')==1 and len(checks)==1
        if slot.get('clear',0)<2 and not extra:continue
        if slot.get('margin',0)<4 or slot.get('reads',0)<2 or slot.get('conflict'):continue
        if not data['lobby'] or data['lobby']['side']!=tr['side']:continue
        proof=[s for s in data['lobby']['slots'] if candidate(s)==uid and s['role']==slot['role']]
        if len(proof)!=1 or proof[0].get('conflict'):continue
        if visual:
            if (extra or slot.get('uid') or slot.get('suggestion')!=uid or len(visual['times'])<3 or
                    proof[0].get('visual_candidate')!=visual or proof[0].get('uid')):continue
        elif slot.get('exact_reads',0)<2 or proof[0].get('exact_reads',0)<2:continue
        held=[w for w in data.get('disputed_tracks',[]) if w['symbol']==k]
        blocked={t for w in held for t in range(w['first'],w['last']+1)}
        observed=defaultdict(list)
        for i,fr in enumerate(tr['frames']):
            if i in blocked:continue
            points=[p for p in fr['team'] if p[0]==k]
            if len(points)==1 and points[0][4]>=.82:
                observed[points[0][3]].append(i)
        observed={seg:times for seg,times in observed.items() if len(times)>=3}
        if not observed:continue
        clips=[]
        def add(kind,a,b,seg,tags):
            if seg not in observed or a>b or a<0 or b>=len(tr['frames']):return
            if any(w['first']<=b and w['last']>=a for w in held):return
            hits=[t for t in observed[seg] if a<=t<=b]
            if not hits:return
            clips.append(dict(kind=kind,first=a,last=b,segment=seg,samples=len(hits),
                vod_s=round(tr['start']+a/tr['fps'],3),tags=tags))
        for w in tr.get('movement',[]):
            if w['symbol']==k:
                add('movement',w['start'],w['end'],w['segment'],w['context']['tags'])
        for w in tr.get('contact_windows',[]):
            if w['symbol']==k and w['basis']=='Visible':
                add('possible touch',w['start'],w['end'],w['segment'],[w['basis']])
        for w in tr.get('transitions',[]):
            for path in w['paths']:
                if path['symbol']==k:
                    add('possible turnover',w['start'],w['end'],path['segment'],[])
        radar={i for samples in observed.values() for i in samples}
        camera=set()
        for path in data.get('camera_tracks',[]):
            if (path['symbol']!=k or not path.get('checked')
                    or path['agreements'][0][1] not in observed):continue
            if any(w['first']<=path['last'] and w['last']>=path['first'] for w in held):continue
            camera.update(r[0] for r in path['reads'])
            a,b=path['first'],path['last']
            clips.append(dict(kind='camera track',first=a,last=b,segment=path['segment'],
                samples=len(path['reads']),vod_s=round(tr['start']+a/tr['fps'],3),
                tags=[str(len(path['agreements']))+' position checks',str(len(path['contacts']))+' possible contacts']))
        out['players'].append(dict(vpg_user_id=uid,role=slot['role'],symbol=k,
            camera_samples=len(camera),extra_samples=len(camera-radar),combined_samples=len(camera|radar),
            source=slot.get('handle_source') or 'vpg',reads=slot['exact_reads'],
            times=slot.get('exact_times',[]),observations=sum(map(len,observed.values())),
            zones=distribution((r for r in zones.get(k,[]) if r[0] not in blocked),observed),
            segments=len(observed),clips=sorted(clips,key=lambda w:w['first'])))
        if held:out['players'][-1]['disputed']=held
        if extra:out['players'][-1]['kickoff_check']=checks[0]
        if visual:
            out['players'][-1].update(source='visual candidate',times=visual['times'],
                                      tentative=True,reads=len(visual['times']))
    if data.get('camera_tracks'):out['camera_tracks']=data['camera_tracks']
    if data.get('control'):add_controls(out['players'],data['control'],tr)
    return out

