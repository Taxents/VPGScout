"""Refresh the isolated queue preview with the current gap audit and pitch template."""
from .check_interleaved import inputs,LAB,measure,Counter,save,write_view,json
from .baseline import digest
from .check_star_identity import page
from .replay_gaps import audit


def run():
    _,d,raw,temp=inputs()
    folder=next((LAB/'interleaved-worker').glob('auto_1658021*'))
    previous=LAB/'witness-worker'/folder.name
    for name in ['camera-control.json','lineup-control.json','lineup-players.json']:
        assert digest(previous/name)==digest(folder/name)
    data=page(folder/'lineup.html')
    old=page(previous/'lineup.html')
    assert data['tracking']==old['tracking'] and data['track_key']==old['track_key']
    tr=data['tracking']
    m=data['motion']
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    layer=dict(m)
    for k in ('fills','replacements'):layer[k]={int(i):v for i,v in m[k].items()}
    gaps=audit(tr,layer,d['live'],blocked,temp)
    if 'unresolved' in m:assert m['unresolved']==gaps
    m['unresolved']=gaps
    metrics=measure(data,d,m)
    assert sum(v['interruptions'] for v in metrics.values())==len(gaps)
    results=dict(previous=measure(old,d,old['motion']),current=metrics,reasons=Counter(g['reason'] for g in gaps))
    print(results['current']['RCB'],results['reasons'])
    write_view(data,LAB/'interleaved-review.html')
    save(LAB/'interleaved-worker-audit.json',results)


if __name__=='__main__':run()
