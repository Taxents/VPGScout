"""Audit resets against source motion and simulate slot permutations in intact play."""
import json
from collections import Counter
from pathlib import Path
import sys
import numpy as np
from .state_capture import load
from .state_reset_links import audit, adjacent, solve


def check(folder,cache):
    data=json.loads((folder/'timeline.json').read_bytes())
    rows=load(data,cache/folder.name)
    frames=data['frames']
    print(folder.name,audit(frames))
    from .state_spacing import restore_and_check as check_spacing
    from .state_throw_in import restore_and_check as check_throws
    frames=check_throws(check_spacing(frames),rows,data['projection_model'])
    if any('fusion_prior' in f for f in frames):
        from .state_player_fusion import restore_and_check as check_markers
        from .radar_recovery import load as registered_scans
        frames=check_markers(frames,registered_scans(data))
    if any('touch_fit' in f or 'touch_prior' in f for f in frames):
        from .state_aerial_touch import collect as touch_data,restore_and_check as check_touch
        from .radar_recovery import load as scans_for
        scans=scans_for(data)
        for i,f in enumerate(frames):
            if 'touch_fit' in f:
                end,evidence,model=f['touch_fit']
                assert evidence==touch_data(rows,scans,i,end,data['projection_model'])
                print('Aerial touch',i,end,model)
        frames=check_touch(frames)
    if any('reveal' in f or 'stationary_proof' in f or 'deflection_fit' in f or 'runup_fit' in f for f in frames):
        from .state_dual import binding
        from .state_reveal import collect,restore_and_check
        from . import state_stationary
        from . import state_deflection
        from . import state_runup
        prior=state_runup.restore_and_check(frames)
        restore_and_check(state_stationary.restore_and_check(state_deflection.restore_and_check(prior)))
        sensors=json.loads((folder/'evaluation.json').read_bytes())['sensors']
        radar=sensors['radar']
        pair=json.loads((cache.parent/'pair-review.json').read_bytes())
        second=json.loads((cache.parent/'noir-secondary-camera.json').read_bytes())
        second.update(periods=pair['periods'],shift=pair['windows'][0]['shift'])
        peer=load(binding(data,second),cache/'opponent-30')
        for i,f in enumerate(frames):
            if 'runup_fit' in f:
                end,evidence=f['runup_fit']
                assert evidence==state_runup.collect(rows,peer,data['projection_model'],sensors,i,end)
                print('Restart taker',i,end,state_runup.solve(prior,i,end,evidence))
            if 'deflection_fit' in f:
                end,evidence,model=f['deflection_fit']
                with np.load(cache.parent/'solo-stream.npz') as raw:
                    assert str(raw['vod'])==str(data['vod']) and raw['start']==data['start'] and raw['hz']==6
                    scans=np.split(raw['points'],raw['offsets'][1:-1])
                    assert evidence==state_deflection.collect(rows,peer,scans,i,end,data['projection_model'])
                print('Deflection',i,end,model)
            if 'stationary_proof' in f:
                end,proof=f['stationary_proof']
                assert proof==state_stationary.collect(peer,i-1,end)
                print('Stationary peer ball',i,end,len(proof))
            if 'reveal' not in f:continue
            end,scans,runs=f['reveal']
            assert scans==collect(rows,radar,peer,second['shift'],i+1,end)
            print('Observed restart',i+1,end,len(runs))
    def flow(i):return [r[0] for r in rows[5*i-2:5*i+3]]
    for i in adjacent(frames):
        assert solve(frames,i,flow(i))==frames[i].get('reset_link')
    rng=np.random.default_rng(42)
    stats=Counter()
    for i in range(2,len(frames)-1,5):
        seq=[f.copy() for f in frames[i-2:i+2]]
        if any(not f['live'] or f['cut'] for f in seq):continue
        seq[2]['cut']=True
        permutations={}
        for side in ('team','other'):
            perm=rng.permutation(11)
            permutations[side]=perm
            for f in seq[2:]:f[side]=[f[side][j] for j in perm]
        stats['trials']+=1
        links=solve(seq,2,flow(i))
        if not links:continue
        stats['accepted']+=1
        for side in permutations:
            for j,k in enumerate(links[side]):
                if k<0:continue
                stats['linked']+=1
                stats['slot_disagreement']+=int(permutations[side][k]!=j)
    print(stats)


if __name__=='__main__':
    folder,cache=map(Path,sys.argv[1:])
    for name in ('siege','noir'):check(folder/name,cache)
