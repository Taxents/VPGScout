"""Offline joint reconstruction. Runs exclusively on the non-publishable replay."""
import json
from pathlib import Path
from collections import Counter
import numpy as np
from .state_geometry import reconstruct,modes
from .state_graph import Imputer
from .state_players import recover_players
from .state_ball import corner_setup,boundary_setup,held_restart,rank,flights,recover_ball,contact_gaps
from .state_observations import peer_views
from .state_motion import measure,refine
from .revision import publish,activate,encode


def solve(d,rows,secondary=None,heartbeat=lambda:None,cues=None,changes=(),alternate=None,peaks=None,classic=None):
    if d.get('analysis_eligible') is not False or d.get('fps')!=6 or not d.get('persistent_slots'):
        raise ValueError('Only a persistent, display-only 6 Hz review is supported')
    if 'state_hz' in d:raise ValueError('Already reconstructed')
    fs=d['frames']
    if len(rows)!=len(fs)//6*30 or any(f['live'] for f in fs[len(rows)//5:]):
        raise ValueError('Incomplete observation timeline')
    if secondary and (secondary['mid'],secondary['primary'],secondary['start'])!=(d['id'],d['vod'],d['start']):
        raise ValueError('Unbound alternate feed')
    stats=Counter()
    before=measure(fs)
    cams=reconstruct(d,rows)
    heartbeat()
    for i,f in enumerate(fs):
        if not f['live']:continue
        f['camera_mode']=modes(f)
        if i in cams:
            c=cams[i]
            f['camera_pose']=[*c.xy.round(4).tolist(),round(c.scale,7),round(c.sigma,3)]
    corner_setup(fs,rows,d['projection_model'],stats)
    boundary_setup(fs,rows,cams,stats)
    held_restart(fs,rows,cams,stats)
    from .state_release import keeper,clearance
    keeper(fs,rows,cams,stats)
    clearance(fs,rows,cams,cues or {},stats)
    from .state_restarts import recover
    recover(fs,stats)
    from .state_goal import recover as recover_goal
    recover_goal(fs,changes,stats)
    imp=Imputer(fs)
    peer,rays=peer_views(secondary,fs,imp.x)
    heartbeat()
    b,sensors=recover_players(fs,rows,cams,peer,imp,stats)
    for h in (1,3,6,12,24):imp.train(h)
    heartbeat()
    raw=rank(rows,cams,fs,stats)
    flights(fs,cams,raw,rays,stats)
    contact_gaps(fs,raw,imp,stats)
    from .state_ball import supported_run
    supported_run(fs,raw,imp,stats)
    recover_ball(fs,cams,raw,b,imp,stats)
    from .state_exit import recover as recover_exit
    recover_exit(fs,rows,cams,stats)
    kit=np.array(sensors['kit']) if sensors['kit'] else None
    from .state_transfer import recover as recover_feet
    recover_feet(fs,rows,cams,kit,stats)
    from .state_hud import recover as recover_hud
    recover_hud(fs,rows,sensors['radar'],stats)
    if alternate is not None:
        from .state_dual import recover as dual_recover,binding
        if not binding(d,secondary) or len(alternate)!=len(rows):raise ValueError('Unbound dense camera')
        sensors['opponent']=dual_recover(fs,rows,alternate,cams,secondary['shift'],stats)
        heartbeat()
    from .state_arc import recover as recover_arcs
    recover_arcs(fs,raw,cams,stats)
    from .state_smoother import smooth
    from .state_graph import tensor
    smoothing=smooth(fs,tensor(fs),stats)
    heartbeat()
    refine(fs,rows,cams,raw,kit,stats)
    from .state_fades import recover as continue_play
    continue_play(fs,rows,sensors['radar'],peaks,stats,d['projection_model'],kit)
    from .state_corner_flight import recover as corner_flights
    corner_flights(fs,rows,peaks,stats)
    from .state_tracklets import recover as local_players
    local_players(fs,peaks,alternate,secondary['shift'] if alternate is not None else None,stats,rows,kit)
    from .state_departure import recover as departure
    departure(fs,rows,cams,stats)
    from .state_impact import recover as impacts
    impacts(fs,rows,stats)
    from .state_flag_setup import recover as flags
    flags(fs,rows,alternate,stats)
    from .state_contact_motion import recover as contact_motion
    contact_motion(fs,rows,cams,stats)
    from .state_fade_ball import recover as fade_camera
    fade_camera(fs,rows,cams,stats)
    from .state_view_bridge import recover as bridge_views
    bridge_views(fs,rows,d['projection_model'],stats)
    from .state_set_ball import recover as set_ball
    set_ball(fs,stats)
    from .state_net import recover as net_rebound
    net_rebound(fs,rows,d['projection_model'],stats)
    from .state_start_depth import recover as release_depth
    release_depth(fs,rows,sensors['radar'],stats)
    from .state_start_shape import recover as start_shape
    start_shape(fs,rows,classic,stats)
    from .state_keeper_slots import recover as keeper_slots
    keeper_slots(fs,rows,sensors['radar'],stats)
    from .state_occupancy import recover as occupancy
    occupancy(fs,rows,sensors['radar'],alternate,secondary['shift'] if alternate is not None else None,stats)
    from .state_pan_flight import recover as pan_flight
    pan_flight(fs,rows,alternate,d['projection_model'],stats)
    from .state_open_runs import recover as open_runs
    open_runs(fs,stats)
    from .state_reveal import recover as reveal
    reveal(fs,rows,sensors['radar'],alternate,secondary['shift'] if alternate is not None else None,stats)
    from .state_stationary import recover as stationary
    stationary(fs,alternate,stats)
    from .state_deflection import recover as deflections
    deflections(fs,rows,alternate,peaks,d['projection_model'],stats)
    from .state_runup import recover as runup
    runup(fs,rows,alternate,d['projection_model'],sensors,stats)
    from .state_aerial_touch import recover as aerial_touch
    aerial_touch(fs,rows,peaks,d['projection_model'],stats)
    from .state_player_fusion import recover as marker_runs
    stats.update(marker_runs(fs,peaks))
    from .recovery_pair import recover as separate
    stats.update(separate(fs,rows,d['projection_model'],kit))
    from .state_reset_links import recover as reset_links
    reset_links(fs,rows,stats)
    after=measure(fs)
    if after['player_jumps']>before['player_jumps'] or after['ball_jumps']>before['ball_jumps']:
        raise ValueError(f'Trajectory discontinuity: {before}, {after}')
    d['state_hz']=30
    d['title']+=' · Game state'
    return dict(observations=len(rows),calibrated=len(cams),modes=Counter(f['camera_mode'] for f in fs if f['live']),
                peer_frames=len(peer),peer_offsets=Counter(u-t for t,(u,*_) in peer.items()),peer_rays=len(rays),
                sensors=sensors,imputation=imp.report,smoothing=smoothing,changes=stats,before=before,after=after)


def build(source,cache,target,name,other=None):
    from .state_capture import load
    from .check_continuous_replay import audit
    from .pitch_inputs import REFERENCE
    data=(source/name/'timeline.json').read_bytes()
    d=json.loads(data)
    secondary=json.loads(other.read_bytes()) if other and name=='noir' else None
    cue_path=source.parent/'optical-review-20261213'/(name+'.json')
    cues={int(k):v for k,v in json.loads(cue_path.read_bytes()).items()} if cue_path.exists() else {}
    from .state_dual import binding
    changes=[]
    run={'siege':'colour-peak-worker-20261213T121549Z','noir':'continuity-noir-20261213T113644Z'}.get(name)
    if run:
        for path in (source.parent/run).glob('auto_*/match_analysis.json'):
            original=json.loads(path.read_bytes())
            info=original['source']
            if (info['match_id'],info['offset_s'],info['url'].split('?')[0])==(d['id'],d['start'],'https://www.twitch.tv/videos/'+d['vod']):
                changes=original['coverage']['score_changes']
    alternate=None
    pair_path=source.parent/'pair-review.json'
    if secondary and pair_path.exists() and (cache/'opponent-30/source.json').exists():
        pair=json.loads(pair_path.read_bytes())
        if (pair['mid'],[v['vod'] for v in pair['views']])==(d['id'],[d['vod'],secondary['vod']]):
            secondary.update(periods=pair['periods'],shift=pair['windows'][0]['shift'])
            if (spec:=binding(d,secondary)):alternate=load(spec,cache/'opponent-30')
    peaks=None
    archive=source.parent/'solo-stream.npz'
    if name=='noir' and archive.exists():
        with np.load(archive) as radar:
            if (str(radar['vod']),radar['start'],radar['hz'])!=(str(d['vod']),d['start'],6):
                raise ValueError('Unbound specialist radar')
            peaks=list(np.split(radar['points'],radar['offsets'][1:-1]))
            if len(peaks)==len(d['frames'])-1 and not d['frames'][-1]['live']:peaks.append([])
    classic=None
    symbols=source.parent/'motion-peaks-6.npz'
    if name=='siege' and symbols.exists():
        with np.load(symbols) as radar:
            if (str(radar['vod']),radar['start'],radar['hz'])!=(str(d['vod']),d['start'],6):
                raise ValueError('Unbound classic radar')
            classic=np.split(radar['points'],radar['offsets'][1:-1])
            if len(classic)!=len(d['frames']):raise ValueError('Incomplete classic radar')
    result=solve(d,load(d,cache/name),secondary,cues=cues,changes=changes,alternate=alternate,peaks=peaks,classic=classic)
    print(name,result['changes'],result['after'],flush=True)
    stats=audit(d['frames'],json.loads((REFERENCE/name/'timeline.json').read_bytes())['frames'])
    print(stats,flush=True)
    result['coverage']=stats
    old=json.loads(data)['frames']
    from .state_occupancy import original as before_occupancy
    from .state_pan_flight import original as before_pan
    from .state_open_runs import original as before_runs
    from .state_reveal import original as before_reveal
    from .state_stationary import original as before_stationary
    from .state_deflection import original as before_deflection
    from .state_runup import original as before_runup
    for i,(a,b) in enumerate(zip(old,d['frames'],strict=True)):
        b=before_deflection(before_runup(b))
        b=before_occupancy(before_pan(before_runs(before_reveal(before_stationary(b)))))
        if not a['live'] and b.get('fade') and b['live']:continue
        if a['live']!=b['live'] or a['cut']!=b['cut']:raise ValueError(f'Changed segment {i}')
        if not a['live']:continue
        for key in ('team','other','ball'):
            left=[a[key]] if key=='ball' else a[key]
            right=[b[key]] if key=='ball' else b[key]
            for idx,(p,q) in enumerate(zip(left,right,strict=True)):
                k=2 if key=='ball' else 3
                if p[k]!=7 and q[k]==7:raise ValueError(f'Lost observation at {i}')
                if p!=q and q[k]!=6 and not p[k]==q[k]==7:
                    j=22 if key=='ball' else idx+11*(key=='other')
                    if not (p[k]==q[k] and q[k] in (2,5) and str(j) in b.get('two_sided',{})):
                        raise ValueError(f'Invalid attribution at {i}')
    folder=target/name
    folder.mkdir(parents=True,exist_ok=True)
    publish(folder,d)
    activate(target,folder)
    (folder/'evaluation.json').write_bytes(encode(result))
    (folder/'Review.cmd').write_text('@echo off\n"%~dp0..\\..\\..\\target\\debug\\siege-studio.exe" --review "%~dp0."\n')


if __name__=='__main__':
    import sys
    source,cache,target=map(Path,sys.argv[1:4])
    for name in sys.argv[4:]:build(source,cache,target,name,source.parent/'noir-secondary-camera.json')
