"""Run one comparable radar control across the active full-match test fixtures."""
from pathlib import Path
import json
import sys
import numpy as np
from .baseline import LAB
from .check_star_identity import page
from .field_registration import DEFAULT
from .pitch_first import Scene
from .build_pitch_first import compile_scene
from .revision import publish,encode
from .state_motion import measure

ACTIVE={
    'noir':(1664581,'2953157619',1480,'seven-review/camera-control.json'),
    'mindset':(1654168,'2952239231',4967,'holdout-1654168.npz'),
    'villarreal':(1654206,'2954983539',3043,'disc-holdout.npz'),
}


def inputs(name):
    mid,vod,start,file=ACTIVE[name]
    source=page(LAB/('runs-'+name+'.html'))
    s=source['solo']
    if (s['match_id'],source['vod'],s['start'],s['fps'],s['analysis_eligible'])!=(mid,vod,start,6,False):
        raise ValueError('Wrong fixture')
    if file.endswith('.npz'):
        with np.load(LAB/file) as raw:
            if (int(raw['mid']),str(raw['vod']),int(raw['start']),int(raw['hz']))!=(mid,vod,start,6):
                raise ValueError('Wrong broadcast')
            live=raw['live'].astype(bool).tolist()
            cuts=set(map(int,raw['cuts']))
    else:
        raw=json.loads((LAB/file).read_bytes())
        if (raw['match_id'],raw['offset'],raw['fps'])!=(mid,start,6):raise ValueError('Wrong broadcast')
        live=list(map(bool,raw['live']))
        cuts=set(raw['cuts'])
    if len(live)!=len(s['frames']) or len(live)!=len(s['ball']) or sum(live)!=s['live']:
        raise ValueError('Clock mismatch')
    cuts.update(s.get('cuts',[]))
    radar=[[[p[:3] for p in side if p[3]>0] for side in f] for f in s['frames']]
    scene=Scene(radar,[[[],[]] for _ in live],[None]*len(live),s['ball'],live,cuts,dict(DEFAULT),
                peer={},stops=set(),flight=set(),contacts=set())
    d=dict(schema=2,id=mid,vod=vod,start=start,fps=6,title=' vs '.join(source['clubs']),
           roles={},anonymous=True,queue=[],analysis_eligible=False,episodes=[],sensor_mode='radar',
           frames=[dict(live=ok,cut=i in cuts,control='unknown',team=[],other=[],ball=None)
                   for i,ok in enumerate(live)])
    return scene,d


def score(frames):
    live=[f for f in frames if f['live']]
    all_players=[all(p[3]!=7 for k in ('team','other') for p in f[k]) for f in live]
    ball=[f['ball'][2]!=7 for f in live]
    return dict(live=len(live),players=sum(all_players),ball=sum(ball),
                complete=sum(a and b for a,b in zip(all_players,ball)),motion=measure(frames))


def build(name,folder):
    scene,d=inputs(name)
    compile_scene(scene,d)
    d['title']=d['title'].removesuffix(' · Pitch first')+' · Radar only'
    stats=score(d['frames'])
    print(name,stats,flush=True)
    folder.mkdir(parents=True,exist_ok=True)
    publish(folder,d)
    (folder/'evaluation.json').write_bytes(encode(stats))


if __name__=='__main__':
    dest=Path(sys.argv[1])
    for key in sys.argv[2:] or ACTIVE:build(key,dest/key)
