"""Mask groups of trajectories and compare against withheld pitch detections.

The solver sees only endpoint chords, other players and raw HUD detections.
No hidden footpoints enter the candidate set.
"""
import json
from pathlib import Path
import sys
import numpy as np
from .state_geometry import METRES
from .state_capture import load
from .state_hud import read
from .state_residual_tracks import recover


def test(folder,cache,name,reset=False):
    d=json.loads((folder/name/'timeline.json').read_bytes())
    radar=json.loads((folder/name/'evaluation.json').read_bytes())['sensors']['radar']
    rows=load(d,cache/name)
    if reset:
        from .state_dual import binding
        from .state_tracklets import extra_views
        secondary=json.loads((cache.parent/'noir-secondary-camera.json').read_bytes())
        pair=json.loads((cache.parent/'pair-review.json').read_bytes())
        shift=pair['windows'][0]['shift']
        secondary.update(periods=pair['periods'],shift=shift)
        other=load(binding(d,secondary),cache/'opponent-30')
    frames=d['frames']
    errors=[]
    rng=np.random.default_rng(42)
    trials=0
    for a in range(10,len(frames)-46,31):
        n=int(rng.choice([9,15,21,30,42]))
        block=frames[a-1:a+n+1]
        if any(not f['live'] or f['cut'] or f.get('fade') for f in block):continue
        p=np.array([[r[1:4] for r in f['team']+f['other']] for f in block])
        direct=np.isin(p[:,:,2],[1,3,4])
        good=np.where(direct[0]&direct[-1]&(direct[1:-1].mean(0)>.55))[0]
        if len(good)<6:continue
        truth=p[:,:,:2]*METRES
        views=[]
        for t in range(a,a+n):
            hud=read(rows,t,radar)
            views.append(hud[hud[:,2]!=2])
        extra=extra_views(a,a+n,None,other,shift) if reset else [([],[])]*n
        for _ in range(3):
            selected=rng.choice(good,size=min(10,len(good)),replace=False)
            path=truth.copy()
            path[:,selected]=np.linspace(truth[0,selected],truth[-1,selected],n+2)
            if reset:path[:,selected]=truth[-1,selected]
            old=path.copy()
            weak=np.zeros((n,22),bool)
            weak[:,selected]=True
            supports={}
            recover(path,weak,views,dict(supplement=extra,exit_ids=selected,
                    transition='corner' if reset else None),supports)
            assert np.array_equal(path[1:-1][~weak],truth[1:-1][~weak])
            trials+=1
            for i,j in zip(*np.where(weak)):
                if p[i+1,j,2]!=4:continue
                errors.append([int((i,j) in supports),np.linalg.norm(truth[i+1,j]-path[i+1,j]),
                               np.linalg.norm(truth[i+1,j]-old[i+1,j]),a,i,int(j)])
    e=np.array(errors)
    print(name,'exit' if reset else 'chord',trials,len(e),flush=True)
    for k in [0,1]:
        group=e[e[:,0]==k]
        if len(group):
            print(k,len(group),np.percentile(group[:,1:3],[50,90,99,100],axis=0).round(3),
                  'worse >2m',sum(group[:,1]-group[:,2]>2),flush=True)
            print('largest regression',group[(group[:,1]-group[:,2]).argmax()],flush=True)


if __name__=='__main__':
    if 'exit' in sys.argv:
        test(Path(sys.argv[1]),Path(sys.argv[2]),'noir',True)
        sys.exit()
    for name in ['siege','noir']:
        test(Path(sys.argv[1]),Path(sys.argv[2]),name)
