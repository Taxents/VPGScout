"""Mask three interior camera fits at a time and measure centre disagreement in metres."""
import json
from pathlib import Path
import sys
import numpy as np
from .state_capture import load
from .state_view_bridge import solve


def run(folder, cache):
    for name in ('siege','noir'):
        d=json.loads((folder/name/'timeline.json').read_bytes())
        rows=load(d,cache/name)
        frames=d['frames']
        errors=[]
        trials=0
        for i in range(0,len(frames)-4,4):
            block=frames[i:i+5]
            if any(not f['live'] or f['cut'] or not f.get('camera_pose') or 'view_from' in f for f in block):
                continue
            trials+=3
            path=solve(block[0]['camera_pose'],block[-1]['camera_pose'],
                       [r[0] for r in rows[i*5+3:i*5+23]],d['projection_model']['ratio'])
            if path:
                expected=np.array([f['camera_pose'] for f in block[1:-1]])
                errors.extend(np.linalg.norm(np.array(path)[:,:2]-expected[:,:2],axis=1))
        print(name,len(errors),trials,np.percentile(errors,[50,90,99,100]))


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
