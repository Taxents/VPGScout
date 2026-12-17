"""Candidate player coverage and team control investigations. No guessed responsibility."""
from collections import Counter,defaultdict
from statistics import median


def possession_context(ledger,roster,contacts=None):
    from .roster_evidence import unique_members,member_on,linked_contact
    members=unique_members(roster)
    def contact(side,evidence,recovery):
        uid=evidence.get('vpg_user_id')
        if not member_on(members,side,uid):return None
        linked=linked_contact(evidence,contacts or {},recovery)
        return dict(candidate_uid=uid if linked else None,samples=evidence['samples'],basis=evidence['basis'],
                    status='candidate at contact' if linked else 'unlinked at contact')
    records=[]
    for event in ledger['events']:
        support=event.get('sequence') or event
        supported=not event['reason'] or bool(event.get('sequence'))
        prev=event['previous_team']
        new=event['team']
        row=dict(event=event['event'],vod_s=event['vod_s'],previous_team=prev,team=new,
                 interval=[event['first'],event['last']],status='possible change' if supported else 'unresolved',
                 last_control=contact(prev,support.get('losses') or {},False) if supported else None,
                 recovery=contact(new,support.get('gains') or {},True) if supported else None,
                 decisive_intervention=None,loss_responsibility=None,
                 evidence=support.get('method') or event['reason'] or 'Control before and after',
                 contacts=event.get('context',{}),next_control=support.get('next_control') or event.get('next_control'))
        records.append(row)
    return records


def build(result,ledger,roster,profiles,events):
    if (ledger['track_key']!=result.summary['track_key'] or ledger['match_id']!=result.summary['match_id']
            or sum(ledger['samples'].values())!=len(result.frames)):
        raise ValueError('Different source for player logs')
    n=len(result.frames)
    known=Counter(p['uid'] for p in roster if p.get('uid'))
    candidates={p['vpg_user_id']:p for p in profiles.values()}
    track_at=defaultdict(dict)
    for tid,actor in result.identities.items():
        uid=actor['vpg_user_id']
        if not uid or uid not in candidates or known[uid]!=1:continue
        profile=candidates[uid]
        if profile.get('track_key')!=ledger['track_key'] or tid not in profile['tracks']:
            raise ValueError('Mismatched player evidence')
        for i in actor['samples']:
            if not 0<=i<n or i in track_at[uid]:raise ValueError('Ambiguous player interval')
            track_at[uid][i]=tid
    control={i:span['team'] for span in ledger['spans'] for i in span['samples']}
    players=[]
    for p in roster:
        uid=p['uid'] if known[p['uid']]==1 else None
        team=('HOME','AWAY')[p['side']]
        observed=track_at.get(uid,{})
        runs=[]
        last=None
        for i,fr in enumerate(result.frames):
            tid=observed.get(i)
            state='unavailable' if not fr.is_live else 'unlinked' if tid is None else (
                'unknown control' if i not in control else 'team control' if control[i]==team else 'opponent control')
            key=(tid,state)
            if last!=key or i in result.cuts and tid is not None:
                runs.append([i,i+1,tid,state])
            else:runs[-1][1]=i+1
            last=key
        players.append(dict(uid=uid,team=team,name=p['name'],lineup_role=p.get('role'),
            observed_samples=len(observed),intervals=runs,events=candidates.get(uid,{}).get('review_events',[])))
    shape={}
    for team in ('HOME','AWAY'):
        behind=[]
        depth=[]
        for i,side in control.items():
            if side!=team:continue
            f=result.frames[i]
            if not f.is_live or not f.ball or f.control_track is None:continue
            members=f.home_players if team=='HOME' else f.away_players
            if len(members)<8 or not any(p.track_id==f.control_track for p in members):continue
            sign=1 if team=='HOME' else -1
            behind.append(sum(sign*(f.ball.x_m-p.x_m)>3 for p in members))
            depth.append(f.ball.x_m if team=='HOME' else 105-f.ball.x_m)
        shape[team]=dict(control_samples=len(behind),median_visible_behind_including_keeper=median(behind) if behind else None,
                         median_ball_depth_m=round(median(depth),2) if depth else None)
    from .roster_evidence import contact_tracks
    contacts=contact_tracks(result.frames,result.identities)
    from .contact_revision import action_links
    log=dict(schema=1,status='review only',match_id=ledger['match_id'],control_key=ledger['control_key'],
                track_key=ledger['track_key'],start_s=ledger['start'],fps=ledger['fps'],samples=n,
                interval_format=['first','stop_exclusive','candidate_track_or_null','state'],
                players=players,changes=possession_context(ledger,roster,contacts),shape=shape,
                contact_links=action_links(ledger,events),
                event_index={e['event_id']:[e['vod_s'],e['action']] for e in events})
    from .lane_review import build as lanes
    log['lane_review']=lanes(result,ledger,log)
    return log

