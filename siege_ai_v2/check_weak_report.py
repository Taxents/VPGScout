"""Replay the archived production inputs. Keep the published review unchanged."""
import json
import numpy as np
from .baseline import LAB,save
from .check_star_identity import page
from .lineup_report import write_view
from .solo_radar import build
from .opponent_paths import recover
from .check_full_opponent import sections


def check():
    folder=next((LAB/'star-integrated').glob('auto_1664581*'))
    d=json.loads((folder/'camera-control.json').read_bytes())
    data=page(folder/'lineup.html')
    old=data['solo']
    store=np.load(LAB/'solo-stream.npz')
    rows=np.split(store['points'],store['offsets'][1:-1])
    assert old['fps']==6 and old['start']==store['start'] and data['vod']==store['vod']
    assert len(rows)+1==len(old['frames']) and not d['live'][-1]
    rows.append(np.empty((0,13),np.uint8))
    assert build(rows,d['live'],d['cuts'],refine=False)['frames']==old['frames']
    out=build(rows,d['live'],d['cuts'])
    assert all(not b or list(b)==a for a,b in zip(old['ball'],out['ball']))
    print('withheld ball samples',sum(bool(a) and not b for a,b in zip(old['ball'],out['ball'])))
    def measured(group):return sorted((x,y,q) for x,y,k,q in group if q)
    changed=0
    for i,fr in enumerate(out['frames']):
        for side,group in enumerate(fr):
            assert len(group)<=11 and len(set(p[2] for p in group))==len(group)
            assert measured(group)==measured(old['frames'][i][side])
            if not d['live'][i]:assert not group
            if i in d['cuts'] and i:assert not {p[2] for p in group}.intersection(p[2] for p in out['frames'][i-1][side])
            if group!=old['frames'][i][side]:changed+=1
    for hit in old['selected']['sightings']:
        i=hit['i']
        pos,=[p for p in old['frames'][i][0] if p[2]==hit['key'] and p[3]]
        hit['key'],=[p[2] for p in out['frames'][i][0] if p[:2]==pos[:2] and p[3]]
    old.update(out)
    data['summary']['anonymous_radar'].update({k:v for k,v in out.items() if k not in ('frames','ball','crossings','contrast','unclassified')})
    data['summary']['anonymous_radar']['gold_samples']=sum(bool(b) for b in out['ball'])
    write_view(data,LAB/'weak-review.html')
    cuts=set(d['cuts'])|{i for i,v in enumerate(d['live']) if not v}
    extra=recover(out['frames'],[(i,y,a,[0,3]) for i,x,y,a in sections()],cuts)
    print(changed,len(extra),sum(len(p['points']) for p in extra))
    save(LAB/'weak-review.json',dict(stats=data['summary']['anonymous_radar'],opposing_diagnostic=extra))


if __name__=='__main__':check()
