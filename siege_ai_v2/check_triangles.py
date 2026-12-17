"""Paired check on manually selected visible triangle centres in one public opening."""
from collections import Counter
import math
from .baseline import LAB,digest,save
from .ball_data import read
from .classic_radar import WEIGHTS,LABELS
from .lineup_tracking import symbol_tracks
from .triangle_radar import clean


# Chosen from the camera crops before querying detections at these timestamps.
LABELS_BY_FRAME={
    735:dict(sky=(19,67),brown=(60,65),orange=(71,43),indigo=(78,55),cyan=(94,74),
             pink=(125,70),purple=(71,94),green=(82,86),cream=(86,92),yellow=(102,92)),
    1055:dict(orange=(35,66),brown=(27,63),grey=(46,43),indigo=(39,57),purple=(21,63),
              cyan=(66,71),pink=(74,84),yellow=(50,94)),
    849:dict(grey=(72,30),pink=(101,52),orange=(24,59),brown=(32,60),
             cyan=(52,67),yellow=(51,90),green=(28,74),cream=(26,70)),
    939:dict(sky=(15,60),yellow=(55,73),cyan=(51,25),green=(52,36),cream=(44,74)),
    528:dict(sky=(16,65),green=(55,92),yellow=(90,115),grey=(94,41),cream=(69,114))}


def evaluate(source):
    rows=[clean(row) for row in source['rows']]
    tracked=symbol_tracks(rows,6)
    result={}
    for name,subset in [('clear',[735,1055,849]),('faded',[939,528])]:
        counts=Counter()
        checks=[]
        for i in subset:
            for label,point in LABELS_BY_FRAME[i].items():
                k=LABELS.index(label)
                p=tracked[i].get(k)
                state='missing' if p is None else 'correct' if math.dist(p[:2],point)<=3 else 'misplaced'
                counts[state]+=1
                checks.append(dict(index=i,label=label,observed=point,tracked=p,state=state))
        result[name]=dict(counts=dict(counts),checks=checks)
    result.update(seconds=source['seconds'],weights=source['weights'])
    return result


def check():
    models={}
    for version,file in [(1,'triangle-probe.json'),(2,'triangle-probe2.json')]:
        src=read(file)
        if (src['mid'],src['vod'],src['start'],src['fps'],len(src['rows']))!=(1665009,'2954983023',2752,6,1080):
            raise ValueError('Different source')
        if src['weights']!=digest(WEIGHTS.with_name(f'triangle-radar-v{version}.pt')):raise ValueError('Different weights')
        r=evaluate(src)
        models[str(version)]=r
        print(version,r['clear']['counts'],r['faded']['counts'])
    save(LAB/'triangle-checks.json',dict(mid=1665009,vod='2954983023',start=2752,fps=6,
        scope='Selected visible markers. No player or possession truth.',models=models))


def rebuild():
    from .radar_probe import crops
    from .classic_radar import load,detect
    from .gpu_bench import guard
    import time
    frames=crops()
    if len(frames)!=1080:raise ValueError('Expected 180 s at six samples per second')
    for version,file in [(1,'triangle-probe.json'),(2,'triangle-probe2.json')]:
        guard()
        path=WEIGHTS.with_name(f'triangle-radar-v{version}.pt')
        net=load('cuda',path)
        rows=[]
        start=time.perf_counter()
        for i in range(0,len(frames),24):
            if i%240==0:guard()
            rows.extend(detect(net,frames[i:i+24]))
        save(LAB/file,dict(mid=1665009,vod='2954983023',start=2752,fps=6,
                           weights=digest(path),seconds=time.perf_counter()-start,rows=rows))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--rebuild',action='store_true')
    if parser.parse_args().rebuild:rebuild()
    check()

