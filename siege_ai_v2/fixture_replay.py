"""Audit camera trials on their registered broadcasts and build new isolated revisions."""
from collections import Counter
import json,sys
from pathlib import Path
import numpy as np
from .fixture_trials import score,ACTIVE
from .check_player_fusion import read
from .check_continuous_replay import audit,REFERENCE
from .state_motion import table,METRES
from . import state_capture,state_throw_in,state_spacing
from .revision import publish,encode,activate


def covered(f):
    return f['live'] and f['ball'][2]!=7 and all(p[3]!=7 for side in ('team','other') for p in f[side])


def comparison(fs,baseline):
    counts=Counter()
    for f,g in zip(fs,baseline,strict=True):
        if g['live'] and not f['live']:raise ValueError('Lost original active sample')
        if not g['live']:
            if f['live']:counts['additional_live']+=1
            continue
        counts['common']+=1
        counts['before']+=int(covered(g))
        counts['after']+=int(covered(f))
        counts['gained']+=int(covered(f) and not covered(g))
        counts['lost']+=int(covered(g) and not covered(f))
    return counts


def build(name,source,control,cache,target):
    folder=source/name
    d,revision=read(folder)
    old,control_revision=read(control/name)
    if (d['id'],d['vod'],d['start'])!=ACTIVE[name][:3] or not d.get('state_hz')==30:
        raise ValueError('Camera source mismatch')
    if any(d[k]!=old[k] for k in ('id','vod','start','fps')):raise ValueError('Wrong control')
    stats=json.loads((folder/'evaluation.json').read_bytes())
    rows=state_capture.load(d,cache/name)
    fs=d['frames'].copy()
    changes=Counter()
    state_throw_in.recover(fs,rows,d['projection_model'],changes)
    changes.update(state_spacing.recover(fs))
    trial=dict(d,frames=fs)
    # Check the on-disk number and key representations too.
    restored=json.loads(encode(trial))['frames']
    base=state_spacing.restore_and_check(restored)
    assert state_throw_in.restore_and_check(base,rows,d['projection_model'])==read(folder)[0]['frames']
    reference=read(REFERENCE/name)[0] if name=='noir' else old
    stats['coverage']=audit(restored,reference['frames'])
    prior=score(d['frames'])
    after=score(restored)
    delta=comparison(restored,old['frames'])
    assert after['complete']==stats['coverage']['all_supported']
    assert after['motion']['overlap']<=prior['motion']['overlap']
    assert not after['motion']['player_jumps'] and not after['motion']['ball_jumps']
    maximum=0.
    for f,g in zip(restored,d['frames'],strict=True):
        if not f['live']:continue
        p,q=table(f)[:22],table(g)[:22]
        assert np.array_equal(p[:,2],q[:,2])
        dist=np.linalg.norm((p[:,:2]-q[:,:2])*METRES,axis=1)
        assert not dist[np.isin(p[:,2],[1,3,4])].any()
        maximum=max(maximum,float(dist.max()))
    assert maximum<=.581
    stats['playback']=dict(source=revision,control=control_revision,before=prior,after=after,
                           common_mask=delta,changes=changes,max_shift=maximum)
    stats['after']=after['motion']
    print(name,stats['playback'],flush=True)
    dest=target/name
    dest.mkdir(parents=True)
    publish(dest,trial)
    (dest/'evaluation.json').write_bytes(encode(stats))
    activate(target,dest)


if __name__=='__main__':build(sys.argv[1],*map(Path,sys.argv[2:]))
