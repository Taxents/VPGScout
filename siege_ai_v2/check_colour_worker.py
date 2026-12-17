"""Confirm held identities are absent from raw role tracking before any estimates."""
from .check_star_identity import page,LAB
from .baseline import digest,save
from .check_trajectory import measure
from .replay_motion import distance
from collections import Counter
import json,shutil


def run():
    folder=next((LAB/'colour-worker').glob('auto_1658021*'))
    previous=LAB/'native-joint-worker'/folder.name
    assert digest(previous/'camera-control.json')==digest(folder/'camera-control.json')
    data=page(folder/'lineup.html')
    old=page(previous/'lineup.html')
    assert old['track_key']!=data['track_key']
    tr=data['tracking']
    d=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))
    m=data['motion']
    assert m['analysis_eligible'] is False
    kept=[s for s in m['spans'] if s.get('colour_checks')]
    rejected=[p for p in tr['rejected_tracks'] if p.get('reason')=='teammate']
    print('held',[(r['symbol'],r['other'],len(r['readings'])) for r in rejected])
    print('calibrated',[(s['key'][0],s['first_fill'],s['last_fill']) for s in kept])
    assert len(kept)==m['colour_windows']
    prior=old['tracking']['frames']
    for h in rejected:
        for i,p in h['readings']:
            prior[i]['team'].remove(p)
            actual=tr['frames'][i]['team']
            assert all(v[0]!=h['symbol'] for v in actual)
            fills=m['fills'].get(str(i),{}).get('team',[])
            assert all(distance(v[1:3],p[1:3])>5 for v in fills if v[0]==h['symbol']),i
    assert tr['frames']==prior
    before=measure(page(previous/'lineup.html'),d,old['motion'])
    after=measure(data,d,m)
    total=sum((Counter(v) for v in after.values()),Counter())
    assert total['interruptions']==len(m['unresolved'])
    print(total,before['RB'],after['RB'])
    changed={}
    x,y=[json.loads((f/'lineup-players.json').read_text(encoding='utf8')) for f in (previous,folder)]
    for a,b in zip(x['players'],y['players'],strict=True):
        if a!=b:changed[a['role']]=[k for k in a if a[k]!=b.get(k)]
    print(changed)
    print([k for k in old['control'] if old['control'][k]!=data['control'].get(k)])
    save(LAB/'colour-worker-audit.json',dict(before=before,after=after,total=total,changed=changed,spans=kept,held=rejected))
    shutil.copyfile(folder/'lineup.html',LAB/'colour-review.html')
    from .desktop_motion import export
    for k in ('replacements','fills','ball_conflicts'):
        m[k]={int(i):p for i,p in m[k].items()}
    cache=export(folder/'match_analysis.json',data,m)
    assert any(p['start']==799 and len(p['points'])==57 for p in cache['joint'])
    save(LAB/'native-joint-colour-cache.json',cache)


if __name__=='__main__':run()
