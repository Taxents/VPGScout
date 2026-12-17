"""Rebuild the three-fixture review and check withheld 30 Hz ball detections."""
from collections import Counter
from copy import deepcopy
import hashlib,json,shutil,sys
from pathlib import Path
import numpy as np
from . import state_aerial_touch as touch
from . import state_capture,radar_recovery
from .state_geometry import Pose,ORIGIN,METRES
from .check_continuous_replay import audit,REFERENCE
from .fixture_trials import score
from .revision import publish,encode,activate


def compare(fs,prior,rows,model,a,b):
    errors=[]
    for i in range(a,b):
        old=prior[i]
        motion=dict(old.get('motion30',[])).get(22)
        for j,(x,y,z) in enumerate(fs[i]['flight3d']['samples'],1):
            t=j/5
            v,w=[np.asarray(fs[u]['camera_pose']) for u in (i,i+1)]
            c=v*(1-t)+w*t
            cam=Pose(c[:2],c[2],model['lens'],model['ratio'],c[3])
            prev=motion[j-1] if motion else np.array(old['ball'][:2])*(1-t)+np.array(prior[i+1]['ball'][:2])*t
            pixels=[p[:2] for p in rows[5*i+2+j][1] if p[2]>=.65]
            uv=[cam.project(np.r_[(np.asarray(pos)-ORIGIN)*METRES,h]) for pos,h in ((prev,0),([x,y],z))]
            errors.append([min((np.linalg.norm(point-p) for p in pixels),default=np.inf) for point in uv])
    med=np.median(errors,axis=0)
    hits=(np.array(errors)<=30).sum(0)
    assert med[1]<med[0] and hits[1]>=hits[0]
    return dict(count=len(errors),within30=hits.tolist(),median=med.round(3).tolist())


def build(base,cache,target):
    folder=base/'noir'
    raw=(folder/'timeline.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==json.loads((folder/'manifest.json').read_bytes())['revision']
    d=json.loads(raw)
    stats=json.loads((folder/'evaluation.json').read_bytes())
    rows=state_capture.load(d,cache/'noir')
    scans=radar_recovery.load(d)
    prior=d['frames']
    fs=prior.copy()
    changes=Counter()
    touch.recover(fs,rows,scans,d['projection_model'],changes)
    assert changes and touch.restore_and_check(fs)==prior
    assert prior==json.loads(raw)['frames']
    tests={}
    for i,f in enumerate(fs):
        if 'touch_fit' not in f:continue
        end,data,meta=f['touch_fit']
        for field in ('pixels','radar'):
            empty={**data,field:[[] for _ in data[field]]}
            assert touch.solve(prior,i,meta['contact'],end,empty) is None
        bad=fs.copy()
        bad[i]=deepcopy(f)
        bad[i]['flight3d']['samples'][0][2]+=1
        try:touch.restore_and_check(bad)
        except AssertionError:pass
        else:raise AssertionError('Modified flight accepted')
        tests[str(i)]=compare(fs,prior,rows,d['projection_model'],i,end)
        print(i,meta,tests[str(i)],flush=True)
    stats['touch_validation']=tests
    stats['changes'].update(changes)
    stats['coverage']=audit(fs,json.loads((REFERENCE/'noir'/'timeline.json').read_bytes())['frames'])
    before,after=score(prior),score(fs)
    assert before['motion']==after['motion'] and after['complete']>=before['complete']
    print(before,after,flush=True)
    dest=target/'noir'
    dest.mkdir(parents=True)
    publish(dest,dict(d,frames=fs))
    (dest/'evaluation.json').write_bytes(encode(stats))
    for name in ('mindset','villarreal'):shutil.copytree(base/name,target/name)
    for name in ('noir','mindset','villarreal'):activate(target,target/name)


if __name__=='__main__':build(*map(Path,sys.argv[1:]))
