"""One-to-one position checks on readable opponent discs. No player or action labels."""
from collections import Counter
import math
import numpy as np
from scipy.optimize import linear_sum_assignment
import torch
from .adapt_temporal import crops,guard,resolve_twitch_hls_url,TemporalRadar
from .baseline import LAB,digest,save
from .classic_radar import load,detect
from .triangle_radar import MODEL,clean
from .check_temporal import measure,peaks
from .check_triangles import evaluate
from .lineup_tracking import opponent_tracks

# Positions transcribed from the original HUD before testing the candidate.
DISCS={
 249:[(37,49),(39,54),(55,51),(102,56),(49,69),(67,68),(107,72),(46,79),(60,87),(84,94),(180,64)],
 250:[(46,46),(49,51),(62,49),(108,51),(56,64),(75,61),(112,69),(56,78),(68,81),(86,86),(185,64)],
 251:[(59,43),(75,48),(62,54),(118,54),(65,63),(89,61),(115,64),(70,80),(82,80),(99,83),(190,64)],
 252:[(73,43),(89,49),(75,56),(123,51),(76,63),(104,62),(113,65),(84,84),(97,78),(114,82),(187,64)],
 750:[(40,30),(68,37),(46,49),(38,52),(50,54),(54,57),(86,49),(20,60),(36,65),(42,68),(90,76)],
 751:[(42,41),(62,42),(55,51),(81,53),(32,58),(21,62),(38,63),(48,61),(56,63),(38,70),(95,86)],
 752:[(42,50),(66,46),(61,60),(70,59),(36,61),(20,63),(36,66),(54,65),(60,70),(39,75),(88,90)]
}

def score(targets,points):
    if not points:return Counter(missing=len(targets))
    cost=np.asarray([[math.dist(p,q[:2]) for q in points] for p in targets])
    i,j=linear_sum_assignment(np.where(cost<=3,cost,1000))
    n=int((cost[i,j]<=3).sum())
    return Counter(correct=n,extra=len(points)-n,missing=len(targets)-n)


def run():
    guard()
    torch.set_num_threads(2)
    weights=LAB/'radar-motion-triangles.pt'
    temporal=TemporalRadar()
    temporal.load_state_dict(torch.load(weights,map_location='cpu',weights_only=True))
    temporal.to('cuda',memory_format=torch.channels_last).eval()
    old=load('cuda',MODEL)
    report={}
    for vod,start,duration in [('2955082351',239,22),('2955082351',740,22),('2954983023',2752,180)]:
        url,_=resolve_twitch_hls_url(vod,prefer_height=720)
        images=list(crops(url,start,duration,hz=6))
        stack=[images[0],*images,images[-1]]
        models={'original':[],'motion':[]}
        for i in range(0,len(images),24):
            if i%192==0:guard()
            models['original'].extend(detect(old,images[i:i+24]))
            models['motion'].extend(peaks(row) for row in measure(temporal,stack[i:i+26]))
        for name,rows in models.items():
            if start==2752:
                stats=evaluate(dict(rows=rows,seconds=duration,weights=digest(weights if name=='motion' else MODEL)))
                report[name+'_triangles']={s:stats[s]['counts'] for s in ('clear','faded')}
                continue
            rows=[clean(r) for r in rows]
            tracked=opponent_tracks(rows,6)
            for sec,points in DISCS.items():
                if not start<=sec<start+duration:continue
                idx=6*(sec-start)
                for stage,candidates in [('detected',[p for p in rows[idx] if p[2]==1]),('tracked',tracked[idx])]:
                    key=name+'_'+stage
                    report.setdefault(key,{})[sec]=dict(score(points,candidates))
        del images,stack
    for name,values in report.items():
        print(name,values if name.endswith('triangles') else dict(sum(map(Counter,values.values()),Counter())))
    save(LAB/'disc-results.json',dict(model=digest(weights),source='2955082351',
        scope='Seven targeted timestamps, two halves, opponent discs only. Additional triangle checks on 2954983023.',
        results=report))


if __name__=='__main__':run()
