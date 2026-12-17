"""Only show lineup candidates on individually supported parts of the replay."""
from collections import Counter,defaultdict
from statistics import median


def profiles(result,ledger,roster,events):
    if (ledger['track_key']!=result.summary['track_key'] or ledger['match_id']!=result.summary['match_id']
            or sum(ledger['samples'].values())!=len(result.frames)):
        raise ValueError('Different source for player profiles')
    fps=ledger['fps']
    from .roster_evidence import unique_members
    members=unique_members(roster)
    names=Counter(p['name'] for p in roster)
    candidates={}
    samples=defaultdict(set)
    tracks={}
    for tid,actor in result.identities.items():
        uid=actor['vpg_user_id']
        if uid not in members or members[uid]['name']!=actor['name']:continue
        side=('HOME','AWAY')[members[uid]['side']]
        name=actor['name']+(f' ({uid})' if names[actor['name']]>1 else '')+' ?'
        rec=candidates.setdefault(uid,dict(team=side,role_label=actor['role'],vpg_user_id=uid,
            symbol=actor['symbol'],name=name,identity_supported=False,status='review only',
            tracks=[],review_events=[],track_key=ledger['track_key']))
        if (rec['symbol'],rec['role_label'])!=(actor['symbol'],actor['role']) or samples[uid].intersection(actor['samples']):
            raise ValueError('Conflicting candidate tracks')
        samples[uid].update(actor['samples'])
        tracks[tid]=(uid,set(actor['samples']))
        rec['tracks'].append(tid)

    controls={}
    for span in ledger['spans']:
        marker=span.get('marker') or {}
        uid=marker.get('vpg_user_id')
        rec=candidates.get(uid)
        for i in span['samples']:
            if i in controls:raise ValueError('Overlapping control evidence')
            controls[i]=(span['team'],None)
        if (not rec or rec['team']!=span['team'] or rec['symbol']!=marker.get('symbol')
            or rec['role_label']!=marker.get('role') or len(set(marker['samples']))<2):continue
        supported=set(marker['samples']).intersection(span['samples'],samples[uid])
        if len(supported)<2:continue
        for i in supported:
            controls[i]=(span['team'],uid)

    from .roster_evidence import contact_tracks
    from .match_evidence import possession_context
    contacts=contact_tracks(result.frames,result.identities)
    evidence={e['event']:e for e in possession_context(ledger,roster,contacts)} if ledger.get('events') else {}
    for row in events:
        category=row['category']
        uid=None
        if row.get('action') in ('POSSESSION_WON','POSSESSION_LOST'):
            recovery=row['action']=='POSSESSION_WON'
            change=evidence.get(row.get('control_event'))
            row['candidate_vpg_user_id']=None
            row['player_username']='Unknown'
            if (change and row.get('control_key')==ledger.get('control_key') and
                    row.get('vod_s')==change['vod_s'] and row['team']==change['team' if recovery else 'previous_team']):
                uid=(change['recovery' if recovery else 'last_control'] or {}).get('candidate_uid')
        elif category in ('RUN','PASS','CARRY'):
            uid=None
            row.pop('candidate_vpg_user_id',None)
            row['player_username']='Unknown'
        first=round(row['timestamp_s']*fps)
        if category=='RUN':
            last=round((row['timestamp_s']+row['duration_s'])*fps)
            actor,visible=tracks.get(row['track_id'],(None,set()))
            if (0<=first<last<len(result.frames) and all(i in visible for i in range(first,last+1))
                    and not any(i in result.cuts for i in range(first+1,last+1))):uid=actor
            row.update(action='OFF_BALL_RUN',run_type='OFF_BALL_RUN',targeted=None)
        elif category in ('PASS','CARRY'):
            tid=row.get('track_id',row.get('track'))
            if category=='PASS':
                row.update(action='PASS',is_first_time=None,ball_height_z_m=None,dwell_ms=None,
                    curvature=None,playstyle_plus=None,precision_indicator=None)
            last=first if category=='PASS' else round(row['end_s']*fps)
            actor,visible=tracks.get(tid,(None,set()))
            if (actor and 0<=first<=last<len(result.frames) and
                    all(i in visible and result.frames[i].is_live and result.frames[i].control_track==tid
                        and controls.get(i)==(row['team'],actor) and (i==first or i not in result.cuts)
                        for i in range(first,last+1))):
                uid=actor
        rec=candidates.get(uid)
        if not rec or rec['team']!=row['team']:continue
        row.update(candidate_vpg_user_id=uid,player_username=rec['name'])
        rec['review_events'].append(row['event_id'])
        key={'POSSESSION_WON':'possible_recoveries','POSSESSION_LOST':'last_control_before_loss',
             'PASS':'passes','CARRY':'carries','OFF_BALL_RUN':'offball_runs'}.get(row['action'])
        if key:rec[key]=rec.get(key,0)+1
        if key=='passes' and row.get('outcome')=='COMPLETE':
            rec['passes_completed']=rec.get('passes_completed',0)+1

    # Compare like phases in a team-relative coordinate system without filling gaps.
    positions=defaultdict(lambda:defaultdict(list))
    for i,frame in enumerate(result.frames):
        if i not in controls:continue
        for p in frame.home_players+frame.away_players:
            uid,visible=tracks.get(p.track_id,(None,()))
            if i not in visible:continue
            phase='attacking' if controls[i][0]==p.team else 'defending'
            positions[uid][phase].append(p.x_m if p.team=='HOME' else 105-p.x_m)
    for uid,rec in candidates.items():
        rec['frames_seen']=len(samples[uid])
        rec['observed_s']=round(len(samples[uid])/fps,1)
        rec['tendencies']=[]
        rec['depth_m']={}
        for phase,points in positions[uid].items():
            if len(points)<fps*5:continue
            depth=round(median(points),1)
            rec['depth_m'][phase]=dict(median=depth,samples=len(points))
            rec['tendencies'].append(f'{phase.capitalize()} · median {depth}m from own goal line ({len(points)/fps:.0f}s)')
    return {p['name']:p for p in candidates.values()}

