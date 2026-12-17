"""Cross-check a recovered sprint with unused HUD ticks and a held-out camera body."""
import json,sys
from pathlib import Path
import numpy as np
from .state_dual import bodies,solve_camera,pose,ORIGIN,METRES,binding
from .state_capture import load
from .state_motion import table
from .state_player_fusion import original


def check(folder,cache):
    d=json.loads((folder/'timeline.json').read_bytes())
    fs=d['frames']
    pair=json.loads((cache.parent/'pair-review.json').read_bytes())
    second=json.loads((cache.parent/'noir-secondary-camera.json').read_bytes())
    second.update(periods=pair['periods'],shift=pair['windows'][0]['shift'])
    other=load(binding(d,second),cache/'opponent-30')
    rows=load(d,cache/'noir')
    sensors=json.loads((folder/'evaluation.json').read_bytes())['sensors']
    model=sensors['opponent']['lens']
    kits=np.array(sensors['opponent']['kit'])
    before=[original(f) for f in fs]
    errors=[]
    visual=[]
    for t in range(4860,4873):
        kind,edge,hits=fs[t]['fusion_sources']['17']
        assert kind=='scan' and edge==4859 and t in hits
        if t!=4872:
            for i in range(1,5):
                points=np.array([p[:2] for p in rows[5*t+2+i][2] if p[3]>200])
                u=i/5
                xy=[table(seq[t])[17,:2]*(1-u)+table(seq[t+1])[17,:2]*u for seq in (before,fs)]
                errors.append([np.linalg.norm((points-p)*METRES,axis=1).min() for p in xy])
        x=table(fs[t])[:22]
        p=(x[:,:2]-ORIGIN)*METRES
        p[x[:,2]==7]=np.nan
        target=p[17].copy()
        p[17]=np.nan
        body=bodies(other,t)
        fit=solve_camera(body,p,model)
        if not fit:continue
        cam=pose(model,(fit['scale'],fit['origin'],fit['n'],fit['mean']))
        if not cam:continue
        dist=np.linalg.norm(cam.ground(body[:,:2])-target,axis=1)
        nearest=body[dist.argmin()]
        visual.append([t,round(float(dist.min()),4),int(np.linalg.norm(kits-nearest[4:],axis=1).argmin())])
    med=np.median(errors,axis=0)
    print('HUD',med,(np.asarray(errors)<1.5).sum(0),'camera',visual)
    assert len(errors)==48 and med[1]<med[0] and np.max(np.array(errors)[:,1])<1.5
    assert len(visual)>=6 and all(v[1]<1 for v in visual)


if __name__=='__main__':check(*map(Path,sys.argv[1:]))
