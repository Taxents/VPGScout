"""Direct comparisons to the previous immutable replay on its entire original mask."""
from collections import Counter
import json
from pathlib import Path
import sys
import numpy as np
from .baseline import LAB
from .pitch_first import distance,match
from .check_continuous_replay import audit
from .revision import encode

BASE=LAB/"pitch-first-20261213T133244728822Z"


def inspect(old,new):
    report=dict(audit(new,old))
    counts=Counter()
    for a,b in zip(old,new,strict=True):
        if not a["live"]:continue
        def states(f):
            return [p[3] for p in f["team"]+f["other"]]+[f["ball"][2]]
        before,after=states(a),states(b)
        for k,r in (("previous",before),("current",after)):
            counts[k+"_complete"]+=7 not in r
            counts[k+"_direct"]+=sum(s in (1,3,4) for s in r)
            counts[k+"_direct_ball"]+=r[-1] in (1,3,4)
        counts["gained"]+=7 in before and 7 not in after
        counts["lost"]+=7 not in before and 7 in after
        counts["missing_ball_to_direct"]+=before[-1]==7 and after[-1] in (1,3,4)
        if before[-1] in (1,3,4) and after[-1] in (1,3,4):
            counts["both_direct_ball"]+=1
            counts["changed_ball_over_3m"]+=distance(a["ball"],b["ball"])>3
        for key in ("team","other"):
            pts=[p[1:3] for p in a[key] if p[3] in (1,3,4)]
            now=[p[1:3] for p in b[key] if p[3] in (1,3,4)]
            counts["prior_direct_players"]+=len(pts)
            counts["retained_within_1_6m"]+=len(match(pts,now,1.6))
    report.update(counts)
    return report


if __name__=="__main__":
    root=Path(sys.argv[1])
    output={}
    for name in ("siege","noir"):
        def load(d):return json.loads((d/name/"timeline.json").read_bytes())["frames"]
        output[name]=inspect(load(BASE),load(root))
        print(name,output[name])
    (root/"sensor-delta.json").write_bytes(encode(output))
