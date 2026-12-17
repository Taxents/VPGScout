"""Camera trial for a registered fixture. Keeps radar controls and app data separate."""
import json
from pathlib import Path
import sys
import numpy as np
from .fixture_trials import inputs,score,compile_scene,publish,encode
from .state_capture import capture,load
from .state_graph import tensor
from .state_dual import lens_and_kits,bodies
from .state_observations import compatible_shirts
from .game_state import solve
from .check_continuous_replay import audit
from .radar_recovery import load as radar_scans
from .kit_neighbours import Shirts,labels,compare


def third_colour_runs(rows,kits,live,cuts):
    """Require a moving track with four consecutive incompatible shirt readings."""
    from scipy.spatial.distance import cdist
    from .state_observations import pairs
    excluded=set()
    previous=np.empty((0,2))
    chains={}
    for t,ok in enumerate(live):
        body=bodies(rows,t) if ok else np.empty((0,7))
        if t in cuts:chains={}
        bad=~compatible_shirts(body[:,4:],kits)
        current=body[:,:2]
        links={j:i for i,j in pairs(cdist(previous,current),39)}
        active={}
        for j in np.flatnonzero(bad):
            seq=chains.get(links.get(j),[])+[(t,int(j))]
            active[j]=seq[-4:]
            if len(seq)>=4:excluded.update(seq)
        chains=active
        previous=current
    return excluded


def main(name,base,cache,target):
    scene,d=inputs(name)
    control=json.loads((base/name/'timeline.json').read_bytes())
    if any(control[k]!=d[k] for k in ('id','vod','start','fps','sensor_mode')):raise ValueError('Wrong control')
    if [f['live'] for f in control['frames']]!=scene.live:raise ValueError('Different source mask')
    try:rows=load(d,cache/name)
    except FileNotFoundError:
        capture(d,cache/name)
        rows=load(d,cache/name)
    stats=reconstruct(name,scene,d,control,rows,radar_scans(d))
    folder=target/name
    folder.mkdir(parents=True,exist_ok=True)
    publish(folder,d)
    (folder/'evaluation.json').write_bytes(encode(stats))


def reconstruct(name,scene,d,control,rows,scans,heartbeat=lambda:None,*,peer=None,changes=None):
    """Reconstruct from caller-bound evidence, including non-trial fixtures."""
    if (len(scans)!=len(scene.live) or len(rows)!=len(scene.live)//6*30 or
            [f['live'] for f in control['frames']]!=scene.live or
            any(control[k]!=d[k] for k in ('id','vod','start','fps'))):
        raise ValueError('Mismatched source or observation lengths')
    heartbeat()
    observed=tensor(control['frames'])
    model,kits=lens_and_kits(rows,observed)
    if model is None:raise ValueError('Camera or kit calibration ambiguous')
    print(name,model,kits,flush=True)
    scene.model=model
    samples=labels(rows,observed,model)
    test=compare(samples) if len(samples)>=200 else None
    learned=None
    if test is not None and test[1,0]>test[0,0] and test[1,1]<test[0,1]:
        learned=Shirts(samples)
    print(name,'shirt validation',test,flush=True)
    scene.ball_peaks={}
    excluded=third_colour_runs(rows,kits,scene.live,scene.cuts)
    scene.disputed_shirts=set()
    print(name,'third colour exclusions',len(excluded),flush=True)
    for t in range(len(rows)//5):
        if t%180==0:heartbeat()
        if not scene.live[t]:continue
        body=bodies(rows,t)
        sides=learned.predict(body[:,4:],kits) if learned else None
        for j,(x,y,h,q,b,g,r) in enumerate(body):
            distances=np.linalg.norm(kits-[b,g,r],axis=1)
            side=int(sides[j]) if learned else (int(distances.argmin()) if abs(distances[0]-distances[1])>=35 and min(distances)<90 else -1)
            if q>=.68 and side>=0:
                if (t,j) in excluded:scene.disputed_shirts.add((t,side,len(scene.feet[t][side])))
                scene.feet[t][side].append([float(x),float(y),None])
        peaks=rows[5*t+2][1]
        if peaks:
            scene.camera_ball[t]=peaks[0]
            scene.ball_peaks[t]=peaks
    from .recovery_touchline import detect
    scene.touchline_pixels=detect(scene,rows)
    for t,point in scene.touchline_pixels.items():
        scene.camera_ball[t]=point[:3]
        d["frames"][t]["touchline_pixel"]=point
    d['sensor_mode']='camera_radar'
    secondary,alternate=peer if peer else (None,None)
    other=None
    if secondary:
        from .second_camera import bound
        from .state_dual import binding
        if not binding(d,secondary):
            raise ValueError("unverified secondary clock")
        other=bound(secondary,d,scene.pitch_cues)
    result=compile_scene(scene,d,other)
    print('Pitch first',score(d['frames']),flush=True)
    heartbeat()
    if changes is None:
        changes=d.get("source_screen",{}).get("coverage",{}).get("score_changes",())
    stats=solve(d,rows,secondary=secondary,alternate=alternate,peaks=scans,
                heartbeat=heartbeat,cues=scene.pitch_cues,changes=changes)
    if secondary:
        d.update(peer_vod=secondary["vod"],periods=secondary["periods"],
                 peer_alignment=dict(samples=stats["peer_frames"],offsets=stats["peer_offsets"],
                                     rays=stats["peer_rays"],dense=bool(alternate)))
    stats['coverage']=audit(d['frames'],control['frames'])
    stats['touchline_pixels']=len(scene.touchline_pixels)
    stats['initial']=result
    stats['shirt_validation']=dict(learned=bool(learned),samples=len(samples),
                                   counts=test.tolist() if test is not None else None)
    print(name,stats['coverage'],stats['after'],flush=True)
    return stats


if __name__=='__main__':
    try:
        main(sys.argv[1],*map(Path,sys.argv[2:]))
    except InterruptedError as error:
        if str(error)!='Paused for FC or unavailable process list':raise
        raise SystemExit(75) from error
