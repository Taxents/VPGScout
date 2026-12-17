"""Audit observed match tracks before event attribution. Never consume replay fills."""
from collections import Counter,defaultdict
from math import hypot,isfinite


def audit(frames,cuts,fps):
    if not isfinite(fps) or fps<=0:raise ValueError('Invalid sample rate')
    totals=Counter()
    by_side={side:Counter() for side in ('HOME','AWAY')}
    track_names=defaultdict(set)
    owners={}
    conflicts=set()
    last={}
    runs={}
    worst=[]
    previous=None
    ball=None
    lost=0
    for j,f in enumerate(frames):
        t=f.timestamp_s
        if not isfinite(t) or previous is not None and t<=previous:
            raise ValueError('Non-monotone match time')
        if not f.is_live or f.frame_idx in cuts or previous is not None and t-previous>1.6/fps:
            last.clear()
            runs.clear()
            ball=None
            lost=0
        previous=t
        if not f.is_live:continue
        totals['live']+=1
        players=[p for p in f.home_players+f.away_players if p.source!='rts_imputed']
        counts=Counter(p.track_id for p in players)
        names=Counter(p.username for p in players if p.username)
        totals['duplicate_samples']+=int(any(n>1 for n in counts.values()))
        totals['name_collisions']+=int(any(n>1 for n in names.values()))
        for p in players:
            tid=p.track_id
            side=p.team
            if p.username:track_names[tid].add(p.username)
            if (counts[tid]!=1 or owners.setdefault(tid,side)!=side or
                    len(track_names[tid])>1 or p.username and names[p.username]>1):
                conflicts.add(tid)
                last.pop(tid,None)
                continue
            rec=by_side[side]
            rec['observations']+=1
            rec['longest_run_samples']=max(1,rec['longest_run_samples'])
            prev=last.get(tid)
            last[tid]=(j,t,p.x_m,p.y_m)
            if prev is None:
                rec['starts']+=1
                runs[tid]=1
                continue
            h,s,x,y=prev
            gap=j-h-1
            dt=t-s
            if gap:
                rec['interruptions']+=1
                rec['missing_inside_tracks']+=gap
                rec['brief_interruptions']+=int(gap<=fps)
                rec['single_frame_losses']+=int(gap==1)
                runs[tid]=1
            else:
                runs[tid]+=1
            rec['longest_run_samples']=max(rec['longest_run_samples'],runs[tid])
            shift=hypot(p.x_m-x,p.y_m-y)
            # Same reach envelope as radar_world._continuous. Flag only local links.
            if dt<=1 and shift>1.25+13*dt:
                conflicts.add(tid)
                rec['jumps']+=1
                worst.append((round(shift-13*dt,3),h,j,side,int(tid),round(shift,3)))
        if f.ball is None or f.ball.source=='rts_imputed':
            lost+=1
            totals['ball_missing']+=1
            totals['longest_ball_loss']=max(totals['longest_ball_loss'],lost)
        else:
            if ball:
                s,x,y=ball
                totals['ball_interruptions']+=int(lost>0)
                totals['ball_single_frame_losses']+=int(lost==1)
                totals['ball_jumps']+=int(t-s<=1 and hypot(f.ball.x_m-x,f.ball.y_m-y)>1.3+40*(t-s))
            ball=(t,f.ball.x_m,f.ball.y_m)
            lost=0
    for rec in by_side.values():
        for key in ('observations','starts','longest_run_samples','interruptions','missing_inside_tracks',
                    'brief_interruptions','single_frame_losses','jumps'):
            rec.setdefault(key,0)
    summary=dict(version=1,live_samples=totals['live'],sides=by_side,
                 duplicate_samples=totals['duplicate_samples'],name_collisions=totals['name_collisions'],
                 suspect_tracks=len(conflicts),largest_jumps=[dict(first=h,last=j,side=side,track_id=tid,metres=d)
                 for _,h,j,side,tid,d in sorted(worst,reverse=True)[:12]],
                 ball={k:totals[k] for k in ('ball_missing','longest_ball_loss','ball_interruptions',
                                             'ball_single_frame_losses','ball_jumps')})
    return summary,conflicts


def restrict_names(frames,id_map,rosters,conflicts):
    """Only keep unambiguous supported identities before creating actions."""
    roster_names=defaultdict(list)
    uid_counts=Counter()
    for side,roster in zip(('HOME','AWAY'),rosters,strict=True):
        for r in roster:
            roster_names[r.username.casefold()].append((side,r.username,r.vpg_user_id))
            if r.vpg_user_id:uid_counts[r.vpg_user_id]+=1
    bad=set(conflicts)
    synthetic=set()
    for f in frames:
        for p in f.home_players+f.away_players:
            synthetic.add(f'{p.team}_{p.track_id}')
            if not p.username:continue
            entries=roster_names[p.username.casefold()]
            if (len(entries)!=1 or entries[0][:2]!=(p.team,p.username) or
                uid_counts[entries[0][2]]!=1 or id_map.get(p.track_id,('',))[0]!=p.username):
                bad.add(p.track_id)
    kept={}
    for f in frames:
        for p in f.home_players+f.away_players:
            if not p.username:continue
            if (p.track_id in bad or p.username in synthetic or p.username=='Unknown'
                    or p.source=='rts_imputed' or not f.is_live):
                p.username=''
                p.id_conf=0.
            else:kept[p.track_id]=id_map[p.track_id]
    return kept


def describe(summary):
    sides=summary['sides'].values()
    single=sum(s['single_frame_losses'] for s in sides)
    jumps=sum(s['jumps'] for s in sides)
    splits=sum(summary.get('camera_splits',{}).values())+summary.get('radar_splits',0)
    return (f"Before replay smoothing · {splits} track splits · {single} single-sample player gaps "
            f"inside tracks · {jumps} flagged jumps remaining · {summary['ball']['ball_interruptions']} ball gaps.")


def split_camera(frames,cuts):
    """Break invalid camera links before OCR. Preserve detections and reset velocity."""
    next_id=max((p.track_id for f in frames for p in f.home_players+f.away_players),default=0)+1
    last={}
    assigned={}
    breaks=Counter()
    for f in frames:
        if not f.is_live or f.frame_idx in cuts:
            last.clear()
            assigned.clear()
        if not f.is_live:continue
        for p in f.home_players+f.away_players:
            old=p.track_id
            prior=last.get(old)
            if prior:
                t,x,y,side=prior
                dt=f.timestamp_s-t
                if dt<=0:raise ValueError('Duplicate camera track or timestamp')
                reason=('side' if side!=p.team else 'absence' if dt>1 else
                        'jump' if hypot(p.x_m-x,p.y_m-y)>1.25+13*dt else None)
                if reason:
                    assigned[old]=next_id
                    next_id+=1
                    breaks[reason]+=1
                    p.vx_m_s=p.vy_m_s=p.speed_m_s=0.
            last[old]=(f.timestamp_s,p.x_m,p.y_m,p.team)
            p.track_id=assigned.get(old,old)
    return dict(breaks)
