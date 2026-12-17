"""Verify serialized long-flight evidence and rotate withheld 30 Hz detections."""
import json
from pathlib import Path
import sys
import numpy as np
from .state_pan_flight import cameras, fit, restore_and_check, proof
from .state_capture import load
from .state_dual import binding


def run(folder,cache):
    d=json.loads((folder/'timeline.json').read_bytes())
    fs=d['frames']
    base=restore_and_check(fs)
    pair=json.loads((cache.parent/'pair-review.json').read_bytes())
    second=json.loads((cache.parent/'noir-secondary-camera.json').read_bytes())
    second.update(periods=pair['periods'],shift=pair['windows'][0]['shift'])
    primary=load(d,cache/folder.name)
    peer=load(binding(d,second),cache/'opponent-30')
    results=[]
    for a,f in enumerate(fs):
        if 'pan_fit' not in f:continue
        b=f['pan_fit']['end']
        data=proof(primary,peer,a,b,d['projection_model'])
        assert data==f['pan_fit']['data']
        cs=cameras(base[a]['camera_pose'],base[b]['camera_pose'],data['flow'],data['ratio'],data['lens'])
        peaks=[]
        errors=[]
        for fold in range(5):
            seen=[[] if j%5==fold else row for j,row in enumerate(data['main'])]
            path,_,_,_=fit(base[a]['ball'],base[b]['ball'],cs,seen)
            peaks.append(float(path[:,2].max()))
            for j in range(fold,len(cs),5):
                pixel=cs[j].project(path[j])
                offsets=[np.linalg.norm(pixel-[x,y]) for x,y,q in data['main'][j]
                         if q>.85 and x<935 and y>24]
                if offsets:errors.append(float(min(offsets)))
        results.append(dict(start=a,end=b,peaks=peaks,candidates=len(errors),
                            within25=sum(e<25 for e in errors),
                            pixel_error=np.percentile(errors,[50,90,100]).tolist()))
    if not results:raise ValueError('No long flight to check')
    print(json.dumps(results,indent=2))


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
