"""Compare simultaneous HUD sampling with the regular replay on a saved VPG game."""
from .check_trajectory import fixture,LAB,APP,build,measure,read,save,np,Counter,json,write_view
from .desktop_motion import paired_playback,export
from .trajectory import proposals,merge
from .marker_witness import timing,aligned,annotate
from .cross_view_motion import add_camera
from .replay_repair import repair
from copy import deepcopy


def inputs():
    data,d=fixture()
    raw=read(LAB/'paired-radar.npz',data,d)
    z=np.load(LAB/'interleaved.npz')
    assert z['track_key']==data['track_key'] and z['vod']==data['vod']
    temp=np.split(z['points'],z['offsets'][1:-1])
    assert len(temp)==len(raw)==2*len(d['live'])
    return data,d,raw,temp


def compare():
    data,d,raw,temp=inputs()
    tr=data['tracking']
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    old=np.load(LAB/'radar-motion-2-12.npz')
    prior=np.split(old['points'],old['offsets'][1:-1])
    print('Identical samples',sum(np.array_equal(a,b) for a,b in zip(prior,temp)),len(temp),flush=True)
    temporal=[r[:,:8] for r in temp[1::2]]
    scores=timing(tr,temporal)
    joined=[p for pair in zip(raw,temp) for p in pair]
    src=APP/'dist/runs/auto_1658021_atlantico_cf_vs_siege_at_4970/match_analysis.json'
    for mode in ('base','fresh','retry','after'):
        data['motion']=build(data,d)
        if mode=='base':
            m=paired_playback(data,d['live'],raw,d)
        elif mode=='fresh':
            m=data['motion']
            merge(tr,m,proposals(tr,joined,d,m,blocked))
        else:
            m=paired_playback(data,d['live'],raw,d if mode=='after' else None)
            offers=proposals(tr,joined,d,dict(m),blocked)
            merge(tr,m,[p for p in offers if aligned(scores,p['left'],p['right'])])
        if mode!='base':
            repair(tr,d,joined,m,blocked)
            if mode!='after':add_camera(data,d,raw,m,blocked)
            annotate(tr,m,temporal,scores)
        summary=measure(data,d,m)
        cache=export(src,data,m)
        print(mode,sum(map(Counter,summary.values()),Counter()),summary['RCB'],len(cache['spans']),
              sum('end_id' in v for v in cache['spans']),len(m.get('replacements',{})),flush=True)


if __name__=='__main__':compare()
