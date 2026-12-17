"""Paired development check on selected legible dots, not an identity benchmark."""
import json
import math
from statistics import median

from .baseline import LAB,digest,save
from .classic_radar import WEIGHTS,LABELS
from .lineup_tracking import symbol_tracks,opponent_tracks,usable


def evaluate(data,samples):
    if (data['match_id']!=samples['mid'] or
            any(data[k]!=samples[k] for k in ('vod','start','fps'))):
        raise ValueError('Mismatched fixture or timebase')
    rows=data['rows']
    team=symbol_tracks(rows,data['fps'])
    other=opponent_tracks(rows,data['fps'])
    correct=missing=misplaced=0
    checks={}
    for idx,targets in samples['labels'].items():
        frame=team[int(idx)]
        errors={}
        for color,xy in targets.items():
            track=frame.get(LABELS.index(color))
            if track is None:
                errors[color]=None
                missing+=1
                continue
            distance=math.dist(track[:2],xy)
            errors[color]=round(distance,2)
            if distance<=3:correct+=1
            else:misplaced+=1
        checks[idx]=errors
    return dict(model=data['weights'],samples=len(rows),seconds=data['seconds'],
        checked=correct+missing+misplaced,within_3px=correct,missing=missing,misplaced=misplaced,
        median_circles=median(map(len,team)),median_triangles=median(map(len,other)),
        possible_ball_frames=sum(len(t)>=4 and sum(k==2 and q>.85 for x,y,k,q in usable(fr))==1
                                 for fr,t in zip(rows,team)),errors_px=checks)


if __name__=='__main__':
    samples=json.loads((LAB/'radar-samples.json').read_text())
    result={}
    for version,name in [('v1','symbols-v1.json'),('v2','symbols-1658021.json')]:
        data=json.loads((LAB/name).read_text())
        if digest(WEIGHTS.with_name(f'flat-radar-{version}.pt'))!=data['weights']:
            raise ValueError('Mismatched model for '+version)
        result[version]=evaluate(data,samples)
        print(version,{k:v for k,v in result[version].items() if k!='errors_px'})
    save(LAB/'radar-metrics.json',dict(fixture=samples['mid'],vod=samples['vod'],
        scope='Selected visible dots, one archive, no player identity or ball labels',models=result))
