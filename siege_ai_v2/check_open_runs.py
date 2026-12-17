"""Mask every fifth tick in the new assignment pass and compare recovered paths."""
from pathlib import Path
import json
import sys
import numpy as np
from scipy.spatial.distance import cdist
from .state_open_runs import scans,restore_and_check,solve,METRES
from .state_observations import pairs


def check(folder,baseline):
    frames=json.loads((folder/'timeline.json').read_bytes())['frames']
    from .state_spacing import restore_and_check as check_spacing
    from .state_throw_in import restore_and_check as check_throws
    frames=check_throws(check_spacing(frames))
    from .state_reveal import restore_and_check as check_reveal
    from .state_stationary import restore_and_check as check_stationary
    from .state_deflection import restore_and_check as check_deflections
    from .state_runup import restore_and_check as check_runup
    from .state_aerial_touch import restore_and_check as check_touch
    from .state_player_fusion import restore_and_check as check_markers
    base=restore_and_check(check_reveal(check_stationary(check_deflections(check_runup(check_touch(check_markers(frames)))))))
    # Reset links describe playback between ticks and leave these assignments unchanged.
    from .state_reset_links import audit
    audit(frames)
    old=json.loads((baseline/'timeline.json').read_bytes())['frames']
    assert len(base)==len(old)
    for f,prior in zip(base,old):
        assert {k:v for k,v in f.items() if k not in ('reset_link','reset_flow')}==prior
    offsets=[]
    available=0
    gains=np.zeros(3,int)
    for a,f in enumerate(frames):
        if 'open_runs' not in f:continue
        info=f['fade']['proof']
        _,b=info['span']
        views=scans(info)
        for t,view in enumerate(views,a):
            for side,key in enumerate(('team','other')):
                for k,field in enumerate([5,3,4]):
                    points=view[(view[:,2]==side)&(view[:,field]>0),:2]
                    def count(row):
                        xy=np.array([p[1:3] for p in row[key]])*METRES
                        return len(pairs(cdist(xy,points),1.65))
                    gains[k]+=count(frames[t])-count(base[t])
        for fold in range(5):
            masked=dict(info,dots=list(info['dots']))
            for t in range(fold,b-a,5):
                masked['dots'][t+1]=[[x,y,s,0,h] for x,y,s,q,h in info['dots'][t+1]]
            estimates={(l+k,j):p for j,l,r,path,_ in solve(base,masked,f.get('open_version',1)) for k,p in enumerate(path)}
            for j,l,r,path,hits in f['open_runs']:
                for k in hits:
                    t=l+k
                    if t%5!=fold:continue
                    available+=1
                    if (t,j) not in estimates:continue
                    pts=views[t]
                    xy=pts[pts[:,2]==j//11,:2]
                    target=xy[np.argmin(np.linalg.norm(xy-path[k]*METRES,axis=1))]
                    offsets.append(float(np.linalg.norm(target-estimates[t,j]*METRES)))
                    if offsets[-1]>2:
                        print('Large divergence',a+t,j,round(offsets[-1],2),path[k],estimates[t,j])
    print(dict(available=available,predicted=len(offsets),gain=gains.tolist(),
               metres=np.percentile(offsets,[50,90,100]).tolist() if offsets else []))


if __name__=='__main__':
    check(*map(Path,sys.argv[1:]))
