"""Source-bound comparison of marker runs against published reviews."""
from pathlib import Path
import json,sys,hashlib
from copy import deepcopy
from .revision import publish,encode,activate
from .fixture_trials import score,ACTIVE
from .state_player_fusion import recover,restore_and_check
from .radar_recovery import load
from .check_continuous_replay import audit,REFERENCE


def read(folder):
    raw=(folder/'timeline.json').read_bytes()
    m=json.loads((folder/'manifest.json').read_bytes())
    d=json.loads(raw)
    if (hashlib.sha256(raw).hexdigest()!=m['revision'] or d['analysis_eligible'] is not False
            or d['fps']!=6 or d['id']!=m['fixture'] or len(d['frames'])!=m['frames']):
        raise ValueError('Unbound source')
    return d,m['revision']


def build(base,other,target,name):
    folder=base/name
    d,revision=read(folder)
    if (d['id'],d['vod'],d['start'])!=ACTIVE[name][:3]:raise ValueError('Wrong fixture')
    stats=json.loads((folder/'evaluation.json').read_bytes())
    donor=None
    sources=dict(primary=revision)
    if (other/name/'manifest.json').exists():
        extra,source=read(other/name)
        if any(d[k]!=extra[k] for k in ('id','vod','start','fps')):raise ValueError('Different source')
        if extra.get('sensor_mode')!='camera_radar':raise ValueError('Different sensor')
        donor=extra['frames']
        sources['alternative']=source
    rows=load(d)
    prior=d['frames']
    fs=prior.copy()
    changes=recover(fs,rows,donor)
    assert restore_and_check(fs,rows,donor)==prior
    assert prior==read(folder)[0]['frames']
    if changes:
        bad=fs.copy()
        i=next(i for i,f in enumerate(fs) if 'fusion_evidence' in f)
        bad[i]=deepcopy(fs[i])
        j=int(next(iter(bad[i]['fusion_sources'])))
        bad[i][('team','other')[j//11]][j%11][1]+=1
        try:restore_and_check(bad,rows,donor)
        except AssertionError:pass
        else:raise AssertionError('Modified position accepted')
    for f,g in zip(prior,fs,strict=True):
        assert f['ball']==g['ball']
        for side in ('team','other'):
            for p,q in zip(f[side],g[side],strict=True):
                if p!=q:assert p[3]==7 and q[3] in (6,7) and p[0]==q[0] and p[4]==q[4]
    before,after=score(prior),score(fs)
    assert after['complete']>=before['complete'] and after['motion']['overlap']<=before['motion']['overlap']
    assert not after['motion']['player_jumps'] and not after['motion']['ball_jumps']
    if d.get('state_hz'):
        stats['coverage']=audit(fs,json.loads((REFERENCE/name/'timeline.json').read_bytes())['frames'])
    stats['fusion']=dict(sources=sources,changes=changes,before=before,after=after)
    print(name,changes,after,flush=True)
    dest=target/name
    dest.mkdir(parents=True)
    publish(dest,dict(d,frames=fs))
    (dest/'evaluation.json').write_bytes(encode(stats))
    activate(target,dest)


if __name__=='__main__':
    base,other,target=map(Path,sys.argv[1:])
    for name in ACTIVE:build(base,other,target,name)
