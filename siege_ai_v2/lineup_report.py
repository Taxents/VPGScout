"""Standalone development report for a verified fixture. No player/stat writes."""
from pathlib import Path
import hashlib,json,re
from .baseline import LAB,digest
from .classic_radar import WEIGHTS,LABELS
from .lineup_tracking import make_report
from .movement import movement_windows,describe,transition_evidence
from .player_evidence import timeline,add_controls


def mark_contacts(data,marks,cuts):
    from .overhead import link,camera_only
    tracking=data['tracking']
    windows=link(tracking,marks,cuts)
    tracking['contact_windows']=windows
    tracking['marker_only']=camera_only(marks,windows,cuts,tracking['fps'])
    data['summary'].update(marker_reads=len(marks),contact_windows=len(windows),
                           marker_only=len(tracking['marker_only']))


def save_evidence(path,value):
    """Keep long camera and radar arrays compact and atomically replace the report."""
    tmp=path.with_suffix('.partial')
    tmp.write_text(json.dumps(value,separators=(',',':'),ensure_ascii=False,allow_nan=False),encoding='utf8')
    tmp.replace(path)


def render(data,output,detail=None):
    if detail:
        for field in ('control','interruptions','ball_timeline','player_log','motion','exchange_review','contact_source'):data.pop(field,None)
    if data.get('tracking') and data.get('track_key'):
        evidence=timeline(data)
        data['review_players']=evidence['players']
        data['summary']['review_players']=len(evidence['players'])
        data['summary']['tentative_players']=sum(bool(p.get('tentative')) for p in evidence['players'])
    if detail and 'control_spans' in detail and data['camera'].get('kit_basis') in ('scoreboard','reviewed'):
        from .control_ledger import build,interruptions
        ledger=build(data,detail)
        data['interruptions']=interruptions(detail,ledger)
        data['control']=ledger
        from .ball_timeline import decode
        data['ball_timeline']=decode(detail,ledger)
        from .exchange_review import audit
        data['exchange_review']=audit(detail,ledger)
        if not ledger.get('track_key'):
            from .contact_revision import basis,camera_log
            contacts=camera_log(ledger,data['players'])
            data['contact_source']=basis(contacts)
            save_evidence(output.with_name(output.stem+'-contacts.json'),contacts)
        save_evidence(output.with_name(output.stem+'-ball.json'),data['ball_timeline'])
        data['summary']['supported_changes']=sum(e['reason'] is None for e in ledger['events'])
        if 'sequence_totals' in ledger:
            data['summary'].update(additional_changes=sum('sequence' in e for e in ledger['events']),
                team_responses=sum('response' in e for e in ledger['events']))
        add_controls(data.get('review_players',[]),ledger,data.get('tracking'))
        if detail.get('cue_version')==1:
            from .pitch_projection import attach
            attach(data)
        save_evidence(output.with_name(output.stem+'-control.json'),ledger)
    if data.get('tracking') and data.get('track_key'):
        save_evidence(output.with_name(output.stem+'-players.json'),evidence)
    if detail and data.get('tracking') and 'live' in detail and 'cuts' in detail:
        from .replay_motion import build as reconstruct_motion
        data['motion']=reconstruct_motion(data,detail)
    write_view(data,output)


def write_view(data,output):
    template=Path(__file__).with_name('lineup.html').read_text(encoding='utf-8-sig')
    template=template.replace('/*ROLE_COVERAGE*/',Path(__file__).with_name('role_coverage.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*REVIEW*/',Path(__file__).with_name('track_review.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*CONTACT_REVISION*/',Path(__file__).with_name('contact_revision.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*CAMERA_REVIEW*/',Path(__file__).with_name('camera_review.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*RUNNER_REVIEW*/',Path(__file__).with_name('runner_review.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*LANE_REVIEW*/',Path(__file__).with_name('lane_review.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*PLAYER_LOG*/',Path(__file__).with_name('review_index.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*SOLO_RADAR*/',Path(__file__).with_name('solo_radar.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*BALL_TIMELINE*/',Path(__file__).with_name('ball_timeline.js').read_text(encoding='utf-8-sig'))
    template=template.replace('/*EXCHANGE_REVIEW*/',Path(__file__).with_name('exchange_review.js').read_text(encoding='utf-8-sig'))
    body=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    tmp=output.with_suffix('.partial')
    tmp.write_text(template.replace('/*DATA*/null',body),encoding='utf8')
    tmp.replace(output)


def radar_only_inputs(symbols,card,coverage,score,fps):
    """Offer anonymous playback only. This never changes the fixture verdict."""
    from .pair_worker import strong
    if (fps!=6 or not symbols or not symbols.get('anonymous_shapes') or symbols.get('rows')
            or not strong(card) or not coverage.get('clock_complete')
            or not score or coverage.get('last_score')!=score):return
    return dict(rows=[],anonymous_shapes=symbols['anonymous_shapes'],fade_shapes=symbols.get('fade_shapes'),
                shape_layout=symbols.get('shape_layout','triangles'),standalone=True)


def write_report(folder,mid,clubs,players,lobby,symbols,fps,start,url,live=None,camera=None,cuts=(),
                 store=None,progress=None,capture=None):
    rows=symbols.get('rows',[])
    layout=symbols.get('layout','circles')
    tracking=make_report(rows,fps,lobby,players,start,live,cuts,layout) if rows else None
    from .triangle_radar import MODEL as triangle_weights
    if tracking:
        from .track_outliers import quarantine,excursions
        quarantine(tracking,live,cuts,symbols.get('interleaved'),LABELS)
        excursions(tracking,live,cuts,symbols.get('paired'),symbols.get('interleaved'),LABELS)
        tracking['movement']=movement_windows(tracking['frames'],fps,
            [s['symbol'] for s in tracking['slots'] if s.get('symbol')],cuts)
    status='candidate tracks' if tracking else ('reader error' if symbols.get('error') else 'unsupported opening')
    summary=dict(status=status,lobby_slots=len(lobby['slots']) if lobby else 0,
        movement_examples=len(tracking['movement']) if tracking else 0,
        radar_slots=sum('symbol' in s for s in tracking['slots']) if tracking else 0,
        role_only=sum(bool(s.get('role_hint')) for s in tracking['slots']) if tracking else 0,
        opponent_role_hints=sum(bool(s.get('role_hint')) for s in tracking['triangles']) if tracking else 0,
        lobby_suggestions=sum(bool(s.get('suggestion') and not s['uid']) for s in lobby['slots']) if lobby else 0,
        exact_names=sum(s['uid'] is not None for s in lobby['slots']) if lobby else 0)
    if lobby:
        summary['platform_matches']=sum(bool(s.get('uid') and s.get('handle_source') in ('psn','xbox','origin'))
                                        for s in lobby['slots'])
    vod=re.fullmatch(r'https://(?:www\.)?twitch\.tv/videos/([0-9]+)(?:\?.*)?',url or '')
    data=dict(match_id=mid,clubs=clubs,players=players,lobby=lobby,tracking=tracking,labels=LABELS,
        vod=vod[1] if vod else None,summary=summary,
        model=digest(triangle_weights if layout=='triangles' else WEIGHTS) if rows else None)
    if symbols.get('red_applied'):
        summary['red_opponents']=symbols['red_votes']
        shape=digest(Path(__file__).with_name('models')/'red-triangles-v1.pt')
        data['model']=hashlib.sha256((data['model']+shape).encode()).hexdigest()
    contacts=detail=None
    if camera and camera.get('status')=='review only':
        detail=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))
        if (detail['match_id']!=mid or detail['offset']!=start or detail['fps']!=fps
                or detail['model']!=camera['model'] or len(detail['ball'])!=len(live)):
            raise ValueError('Camera report mismatch')
        data['camera']=dict(camera,events=detail['changes'])
        if camera.get('kit_basis') in ('scoreboard','reviewed'):
            contacts=detail.get('contacts')
            if (tracking and layout=='circles' and fps==6 and symbols.get('paired') and
                    symbols.get('interleaved') and detail.get('feet') and detail.get('body_marks')):
                from .colour_confusion import check_tracks
                from .cross_view_motion import project_marks
                marks,_=project_marks(tracking,detail,symbols['paired'])
                held=check_tracks(tracking,marks,symbols['interleaved'],live,set(cuts)|set(detail['cuts']),LABELS)
                if held:
                    summary['teammate_conflicts']=sum(len(p['readings']) for p in held)
                    tracking['movement']=movement_windows(tracking['frames'],fps,
                        [s['symbol'] for s in tracking['slots'] if s.get('symbol')],cuts)
                    summary['movement_examples']=len(tracking['movement'])
            from .camera_tracks import attach
            attach(data,detail,cuts)
        if (tracking and layout=='circles' and store is not None and 'contact_points' in detail
                and camera.get('kit_basis') in ('scoreboard','reviewed')):
            from .overhead import observations
            marks=observations(store,detail,tracking['side'],progress)
            mark_contacts(data,marks,cuts)
            artifact=dict(match_id=mid,start=start,fps=fps,marks=marks,
                          cuts=sorted(cuts),windows=tracking['contact_windows'],status='review only')
            pending=folder/'marker-links.partial'
            pending.write_text(json.dumps(artifact,allow_nan=False),encoding='utf8')
            pending.replace(folder/'marker-links.json')
    has_camera=bool(detail and camera.get('kit_basis') in ('reviewed','scoreboard'))
    if (not tracking and fps==6 and symbols.get('anonymous_shapes') and live is not None
            and (has_camera or symbols.get('standalone'))):
        try:
            from .solo_radar import build as anonymous_review
            boundaries=set(cuts)|set(detail['cuts'] if detail else ())
            solo=anonymous_review(symbols['anonymous_shapes'],live,boundaries,
                                  extra=symbols.get('fade_shapes'))
            if solo:
                if not has_camera:
                    solo.update(standalone=True,cuts=sorted(boundaries))
                solo['layout']=symbols.get('shape_layout','triangles')
                data['solo']=dict(solo,start=start,fps=fps,match_id=mid)
                summary['anonymous_radar']={k:v for k,v in solo.items() if k not in ('frames','ball','cuts','crossings','contrast','unclassified')}
                from .anonymous_runs import build as runner_windows
                data['solo']['runners']=runner_windows(data['solo'],boundaries)
                summary['anonymous_radar']['run_clips']=len(data['solo']['runners']['clips'])
                summary['anonymous_radar']['gold_samples']=sum(p is not None for p in solo['ball'])
                if solo['layout']=='triangles':
                    try:
                        from .fragment_motion import join as short_motion
                        from .ball_timeline import boundaries_for
                        stops=boundaries|boundaries_for(detail) if detail else boundaries
                        links=short_motion(solo,symbols['anonymous_shapes'],live,stops)
                        if links:
                            solo['contrast']=[*solo.get('contrast',()),*links]
                            data['solo']['contrast']=solo['contrast']
                            summary['short_motion']=dict(count=len(links),samples=sum(len(w['points']) for w in links))
                    except InterruptedError:raise
                    except Exception as exc:
                        summary['short_motion_error']=type(exc).__name__
                if solo['layout']=='triangles' and symbols.get('peer_motion'):
                    try:
                        from .peer_motion import supplement
                        from .ball_timeline import boundaries_for
                        stops=boundaries|boundaries_for(detail) if detail else boundaries
                        paths=supplement(solo,symbols['peer_motion'],live,stops,symbols['anonymous_shapes'])
                        if paths:
                            data['solo']['peer_paths']=dict(paths=paths,analysis_eligible=False)
                            summary['peer_paths']=dict(count=len(paths),samples=sum(len(w['points']) for w in paths))
                    except InterruptedError:raise
                    except Exception as exc:
                        summary['peer_error']=type(exc).__name__
                if solo['layout']=='triangles' and symbols.get('selected_inputs') and store is not None:
                    try:
                        from contextlib import closing
                        from .baseline import read
                        from .lobby import roster
                        from .star_identity import review
                        db,card,boxes,primary=symbols['selected_inputs']
                        if data['vod']!=primary:raise ValueError('Different source')
                        with closing(read(db)) as conn:
                            participants=roster(conn,mid,clubs)
                        marks=[]
                        selected=review(participants,card,start,store,boxes,
                                        symbols['anonymous_shapes'],solo['frames'],progress,mark_rows=marks)
                        from .ball_timeline import boundaries_for
                        excluded=boundaries|boundaries_for(detail) if detail else boundaries
                        if selected:
                            data['solo']['selected']=selected
                            from .selected_motion import trace
                            selected['passages']=trace(selected,solo['frames'],symbols['anonymous_shapes'],excluded)
                            summary['selected_passages']=len(selected['passages'])
                            from .selected_context import context
                            selected['contexts']=context(selected,solo['frames'],symbols['anonymous_shapes'],excluded)
                            summary['selected_contexts']=len(selected['contexts'])
                        summary['selected_samples']=len(selected['sightings']) if selected else 0
                    except InterruptedError:raise
                    except Exception as exc:
                        summary['selected_error']=type(exc).__name__
                    else:
                        try:
                            from .triangle_camera import build as camera_paths
                            if capture is not None and marks:
                                capture['pitch_marks']=marks
                            recovered=camera_paths(marks,symbols['anonymous_shapes'],data['solo'],live,excluded)
                            if recovered:
                                data['solo']['camera_paths']=recovered
                                summary['camera_paths']=dict(count=len(recovered['paths']),**recovered['checks'])
                        except InterruptedError:raise
                        except Exception as exc:
                            summary['camera_paths_error']=type(exc).__name__
        except InterruptedError:raise
        except (ValueError,TypeError,IndexError) as exc:
            summary['anonymous_radar_error']=type(exc).__name__
    if tracking:
        describe(tracking,contacts)
        if contacts is not None:
            tracking['transitions']=transition_evidence(tracking,data['camera']['events'],cuts)
            summary['transition_examples']=len(tracking['transitions'])
        # A reviewed interval is meaningful only on the exact same timeline,
        # fixture, roster and model. A presentation change does not invalidate it.
        binding=[mid,data['vod'],clubs,players,lobby,data['model'],fps,start,tracking['side'],
                 tracking['slots'],tracking['triangles'],tracking['frames']]
        data['track_key']=hashlib.sha256(json.dumps(binding,sort_keys=True,allow_nan=False,
            separators=(',',':')).encode()).hexdigest()
    if tracking and layout=='circles' and symbols.get('paired') and detail and symbols.get('retain_pairs',True):
        from .radar_observations import save as save_radar
        save_radar(folder/'paired-radar.npz',symbols['paired'],mid=mid,vod=data['vod'],start=start,
                   fps=fps,live=detail['live'],cuts=detail['cuts'],model=data['model'],track_key=data['track_key'])
    render(data,folder/'lineup.html',detail)
    if capture is not None:capture.update(data=data,detail=detail)
    return summary


if __name__=='__main__':
    from .baseline import save
    info=json.loads((LAB/'lobby-1658021.json').read_text(encoding='utf8'))
    sym=json.loads((LAB/'symbols-1658021.json').read_text(encoding='utf8'))
    if sym['match_id']!=info['match_id'] or info['vod']!=sym['vod'] or digest(WEIGHTS)!=sym['weights']:
        raise ValueError('Mismatched fixture or model')
    summary=write_report(LAB,info['match_id'],info['clubs'],info['players'],info['lobby'],sym,
                         sym['fps'],sym['start'],'https://www.twitch.tv/videos/'+info['vod'])
    print(summary)
    save(LAB/'lineup-summary.json',summary)
