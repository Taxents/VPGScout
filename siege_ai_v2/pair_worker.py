"""Optional opposing view. No new fixture, event, roster or scoring writes."""
import json,zlib
from pathlib import Path
from . import lobby,windows
from .view_pair import verify,paired_time
from .pair_observations import capture,peaks,FPS,DURATION
from .pair_registration import registration,ball_runs


def strong(card):
    return bool(card and len(card.get('slots',()))==11 and card.get('side') in (0,1)
                and len({s['uid'] for s in card['slots'] if s.get('uid') and s.get('exact_reads',0)>=2})>=4)


def lobby_evidence(records,players):
    # Lobby slots are observations at a time, never an assignment of radar dots.
    users={p['uid']:p for p in players}
    evidence=[]
    for _,record in records:
        card=record['lobby']
        roles=[]
        for slot in card['slots']:
            p=users.get(slot.get('uid'))
            exact=bool(p and p['side']==card['side'] and slot['exact_reads']>=2)
            roles.append(dict(role=slot['role'],name=p['name'] if exact else None,
                              vpg_user_id=p['uid'] if exact else None,
                              times=slot['exact_times'] if exact else []))
        evidence.append(dict(at=max(card['times']),slots=roles))
    return evidence


def render(info,path):
    html=Path(__file__).with_name('pair_review.html').read_text(encoding='utf-8-sig')
    payload=json.dumps(info,separators=(',',':'),allow_nan=False).replace('<',r'\u003c')
    path.write_text(html.replace('__PAIR_DATA__',payload),encoding='utf8')


def intervals(info):
    changes=info['views'][0]['window']['changes']
    for p in info['periods']:
        choices=[]
        for anchor in p['anchors']:
            if anchor+DURATION>p['end']:continue
            if any(paired_time([p],t) is None for t in range(int(anchor),int(anchor)+DURATION)):continue
            target=min((abs(x['timestamp_s']-anchor-DURATION-6) for x in changes),default=10000)
            choices.append((target if target<=15 else 100+abs(anchor-p['start']-80),anchor))
        if not choices:raise ValueError('No continuous clock interval')
        start=min(choices)[1]
        yield start,paired_time([p],start)


def compare(info,frames,offset,fps,alternate_url,heartbeat):
    fixed=None
    windows_out=[]
    for start,other in intervals(info):
        heartbeat()
        first=round((start-offset)*fps)
        if first<0 or first+round(fps*DURATION)>len(frames):raise ValueError('Outside primary')
        left=[]
        primary,alternate=[],[]
        for k in range(FPS*DURATION):
            if k%36==0:heartbeat()
            frame=frames[first+round(k*fps/FPS)]
            if frame.shape[:2]!=(720,1280):raise ValueError('Different camera scale')
            primary.append(frame[566:694,528:752].copy())
            left.append(peaks(primary[-1]))
        right=capture(alternate_url,round(other,3),heartbeat,crops=alternate)
        result=registration(left,right,fixed)
        fixed=result['shift']
        try:
            from .pair_shapes import compare_crops
            shapes=compare_crops(primary,alternate,fixed,heartbeat)
            if shapes:result['shapes']=shapes
        except InterruptedError:raise
        except Exception as exc:
            result['shape_error']=type(exc).__name__
        result.update(start=start,alternate=other,ball=ball_runs(left,right,fixed),
                      wrong_ball=sum(map(len,ball_runs(left[:-9],right[9:],fixed))))
        windows_out.append(result)
    if len(windows_out)!=2:raise ValueError('Missing period')
    return dict(info,fps=FPS,windows=windows_out)


def record(mid,source,rows,step,start,card):
    return (dict(mid=mid,vod=source,anchors=rows,step=step),
            dict(mid=mid,vod=source,start=start,lobby=card))


def run(conn,job,primary,offset,card,players,board,frames,fps,folder,progress,handles,*,symbols=None):
    from . import auto_queue as q
    def heartbeat():
        progress('PAIR',18,'Checking opposing broadcast')
    if not strong(card) or len(players)!=22 or fps<FPS or not board:
        return dict(status='insufficient primary evidence')
    heartbeat()
    cur=conn.execute('SELECT * FROM fixtures WHERE match_id=?',(job.mid,))
    fixture=dict(zip((c[0] for c in cur.description),cur.fetchone()))
    mid=job.mid
    h,hs,a,az,ko=[fixture[k] for k in ('home_team','home_slug','away_team','away_slug','kickoff_utc')]
    primary_rows=[[offset+t,*row] for t,*row in board]
    step=max(1,round(fps/2))*6/fps
    def eligible(rows,interval):
        return [w for w in windows.evaluate(rows,fixture,step=interval)
                if not set(w['missing'])-{'teams'}]
    candidates=eligible(primary_rows,step)
    if len(candidates)!=1:return dict(status='ambiguous primary clock')
    opening=candidates[0]['start']
    if not 0<=opening-offset<=45:return dict(status='late primary clock')
    channels=q.gather_linked_twitch_channels(conn,mid,h,hs,a,az,11,only_team=(a,h)[card['side']])
    channels=[name for name in channels if name.casefold()!=primary['channel'].casefold()]
    secondary=q.find_matching_twitch_vod(conn,channels,ko,exclude_vods=[primary['vod_id']])
    if not secondary:return dict(status='no opposing archive')
    if secondary['vod_id']==primary['vod_id']:raise ValueError('Duplicate archive')
    # Align archive wall times when both catalogue entries are available.
    # This only centres the scan. Verification uses the match clocks and motion.
    def created(v):
        row=conn.execute('SELECT payload FROM vod_catalogue WHERE login=?',(v['channel'],)).fetchone()
        if row:
            return next((q._parse_iso(e.get('createdAt')) for e in json.loads(row[0])
                         if str(e.get('id'))==v['vod_id']),None)
    t,u=created(primary),created(secondary)
    expected=opening+(t-u).total_seconds() if t and u else secondary['est_offset_s']+120
    lo=max(0,int(expected)-110)
    secs=min(secondary['vod_length_s']-lo,int(candidates[0]['end']-opening)+240)
    if not 480<=secs<=1800:return dict(status='short opposing archive')
    from rapidocr_onnxruntime import RapidOCR
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
    heartbeat()
    alt,_=windows.scan(secondary['hls_url'],lo,secs,4,ocr,heartbeat)
    matches=[w for w in eligible(alt,4) if w['tags']==candidates[0]['tags']]
    if len(matches)!=1:return dict(status='opposing clock or score mismatch')
    start=max(0,matches[0]['start']-5)
    alt_card=lobby.probe(secondary['hls_url'],start,players,heartbeat,handles)
    if not strong(alt_card):return dict(status='weak opposing lobby')
    records=[record(mid,primary['vod_id'],primary_rows,step,offset,card),
             record(mid,secondary['vod_id'],alt,4,start,alt_card)]
    info=verify(fixture,players,records)
    info['lobbies']=lobby_evidence(records,players)
    comparison=compare(info,frames,offset,fps,secondary['hls_url'],heartbeat)
    heartbeat()
    render(comparison,folder/'pair-review.html')
    result=dict(status='aligned',analysis_eligible=False,primary=primary['vod_id'],
                crc32=zlib.crc32((folder/'pair-review.html').read_bytes()),match_id=mid,
                alternate=secondary['vod_id'],primary_side=info['views'][0]['side'],periods=info['periods'],
                exact=[v['exact'] for v in info['views']],
                passages=[dict(start=w['start'],alternate=w['alternate'],paired=w['paired'],
                               mistimed=w['mistimed'],ball_runs=len(w['ball']),
                               shape_controls=w.get('shapes',{}).get('controls')) for w in comparison['windows']])
    if fps==6 and symbols:
        from .anonymous_world import supported
        if supported(result,card['side'],mid,primary['vod_id'],offset,offset+len(frames)/fps):
            from .peer_motion import capture as capture_peer
            try:
                progress('PAIR',18,'Tracking both teams and ball on the opposing broadcast')
                from .second_camera import capture
                args=(secondary['hls_url'],result,comparison['windows'][0]['shift'],offset,len(frames),heartbeat)
                try:
                    margins={}
                    peer,camera=capture(*args,margins=margins)
                    symbols['second_camera']=dict(mid=mid,vod=result['alternate'],primary=result['primary'],
                                                  start=offset,fps=6,rows=camera,periods=result["periods"],margins=margins,
                                                  shift=comparison['windows'][0]['shift'])
                    result['second_camera_samples']=len(camera)
                except InterruptedError:
                    raise
                except (ValueError,RuntimeError,OSError) as exc:
                    result['second_camera_error']=type(exc).__name__
                    peer=capture_peer(*args)
                if peer:
                    symbols['peer_motion']=peer
                    result['peer_samples']=len(peer)
            except InterruptedError:raise
            except Exception as exc:
                result['peer_error']=type(exc).__name__
    return result

