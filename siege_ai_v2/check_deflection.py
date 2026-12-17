"""Check source binding, reconstruction, ablations and unused frame detections."""
from copy import deepcopy
from pathlib import Path
import sys
import json
import numpy as np
from .state_capture import load
from .state_geometry import Pose,ORIGIN,METRES
from .state_deflection import restore_and_check,solve
from .check_reset_links import check
from .radar_arcs import fragments


def verify(folder,cache,previous):
    check(folder,cache)
    d=json.loads((folder/'timeline.json').read_bytes())
    original=json.loads((previous/'timeline.json').read_bytes())
    fs=d['frames']
    from .state_spacing import restore_and_check as check_spacing
    from .state_throw_in import restore_and_check as check_throws
    fs=check_throws(check_spacing(fs))
    from .state_player_fusion import restore_and_check as check_markers
    fs=check_markers(fs)
    from .state_aerial_touch import restore_and_check as check_touch
    fs=check_touch(fs)
    from .state_runup import restore_and_check as check_runup
    fs=check_runup(fs)
    base=restore_and_check(fs)
    def positions(f):
        return {k:v for k,v in f.items() if k not in ('reset_link','reset_flow')}
    assert all(positions(a)==positions(b) for a,b in zip(base,original['frames'],strict=True))
    rows=load(d,cache/folder.name)
    model=d['projection_model']
    with np.load(cache.parent/'solo-stream.npz') as raw:
        radar=np.split(raw['points'],raw['offsets'][1:-1])
    if len(radar)+1==len(fs) and not fs[-1]['live']:radar.append(radar[0][:0])
    known=[f['ball'][:2] if f['live'] and f['ball'][2]==1 else None for f in base]
    candidates=fragments(radar,[f['live'] for f in base],{i for i,f in enumerate(base) if f['cut']},known)
    fits=[i for i,f in enumerate(fs) if 'deflection_fit' in f]
    assert fits
    for a in fits:
        b,data,details=fs[a]['deflection_fit']
        assert len(set(details['radar']) & candidates.keys())>=3
        for key in ('peer','main','radar'):
            trial=dict(data)
            trial[key]=[[] for _ in range(b-a)]
            assert solve(base,a,b,trial) is None
        bad=list(fs)
        bad[a]=deepcopy(fs[a])
        bad[a]['flight3d']['samples'][2][0]+=2
        try:restore_and_check(bad)
        except AssertionError:pass
        else:raise AssertionError('Modified trajectory was accepted')
        errors=[]
        heights=[]
        for i in range(a,b):
            f=fs[i]
            assert f['ball'][2]==6
            heights.append(f['flight3d']['z'])
            for k,(x,y,z) in enumerate(f['flight3d']['samples'],1):
                heights.append(z)
                left,right=[np.array(fs[j]['camera_pose']) for j in (i,i+1)]
                c=left+(right-left)*k/5
                cam=Pose(c[:2],c[2],model['lens'],model['ratio'],c[3])
                uv=cam.project(np.r_[(np.array([x,y])-ORIGIN)*METRES,z])
                errors.append(min((np.linalg.norm(uv-[u,v]) for u,v,q in rows[5*i+2+k][1] if q>.65),
                                  default=float('inf')))
        print('Peak',max(heights),'within 30 pixels',sum(x<=30 for x in errors),'of',len(errors),
              'median, p90, max',np.percentile(errors,[50,90,100]))
        assert np.median(errors)<20 and np.mean(np.array(errors)<=30)>.75


if __name__=='__main__':verify(*map(Path,sys.argv[1:]))
