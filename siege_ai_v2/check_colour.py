"""Audit broadcast-specific confusion on held-back positions and shifted timelines."""
from copy import deepcopy
from collections import Counter
import json,numpy as np
from .check_interleaved import inputs,LAB,save
from .check_star_identity import page
from .colour_confusion import learn,check_tracks,camera_votes
from .cross_view_motion import project_marks
from .replay_motion import distance


def run():
    _,d,raw,tmp=inputs()
    data=page(LAB/'joint-review.html')
    tr=data['tracking']
    m=data['motion']
    cam,_=project_marks(tr,d,raw)
    n=len(tr['frames'])
    controls={}
    for c,r in [(9,0),(-9,0),(0,18),(0,-18),(0,0)]:
        shifted={k:{i+c:p for i,p in path.items() if 0<=i+c<n} for k,path in cam.items()}
        copy=deepcopy(tr)
        rows=tmp[r:]+tmp[:r]
        held=check_tracks(copy,shifted,rows,d['live'],m['boundaries'],data['labels']) or []
        pairs=learn(copy,shifted,rows)
        controls[str((c,r))]=dict(held=sum(len(w['readings']) for w in held),pairs=str(pairs))
        print(c,r,controls[str((c,r))],flush=True)
    # Hide every strong, isolated target reading in the second half.
    # No hidden dot contributes to calibration. Other camera and HUD inputs stay intact.
    copy=deepcopy(tr)
    expected={}
    for t,fr in enumerate(copy['frames']):
        if t<2850:continue
        for p in list(fr['team']):
            if p[0]==4 and p[4]>=.82:
                expected[t]=p[1:3]
                fr['team'].remove(p)
    pairs=learn(copy,cam,tmp)
    print('held back',len(expected),pairs,flush=True)
    results={}
    for lag in (0,-9,9):
        shifted={k:{i+lag:p for i,p in path.items() if 0<=i+lag<n} for k,path in cam.items()}
        _,corrected,votes=camera_votes(copy,shifted,tmp)
        selected=[t for t,k,j,*_ in votes if k==4 and t in expected]
        errors=[distance(corrected[4][t],expected[t]) for t in selected]
        old=[distance(shifted[4][t],expected[t]) for t in selected]
        results[str(lag)]=dict(count=len(selected),over_two=sum(v>2 for v in errors),
            maximum=max(errors,default=None),p95=float(np.percentile(errors,95)) if errors else None,
            camera_p95=float(np.percentile(old,95)) if old else None)
        print(lag,results[str(lag)])
    save(LAB/'colour-controls.json',dict(controls=controls,hidden=len(expected),pairs=str(pairs),results=results))


if __name__=='__main__':run()
