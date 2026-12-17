"""Audit radar reset boundaries against the prior automatic run on the identical VOD."""
from .check_star_identity import page,LAB
from .baseline import save
from .lineup_report import write_view
from collections import Counter
import json


def run():
    folder=next((LAB/'reset-worker').glob('auto_1658021*'))
    previous=LAB/'colour-worker'/folder.name
    old=page(previous/'lineup.html')
    data=page(folder/'lineup.html')
    assert old['vod']==data['vod'] and old['match_id']==data['match_id']==1658021
    assert old['motion']['live_samples']==data['motion']['live_samples']
    resets=data['camera']['radar_resets']
    assert [r['first'] for r in resets]==[397,1405,1918,2091,2403,3363]
    assert all(r['first'] not in (388,1396,4208,4938) for r in resets)
    edges={i for r in resets for i in (r['first'],r['return_frame'])}
    detail=json.loads((folder/'camera-control.json').read_text())
    world=json.loads((folder/'match_analysis.json').read_text())
    cache=json.loads((folder/'playback.json').read_text())
    for i in edges:
        assert i in detail['cuts'] and i in data['motion']['boundaries'] and world['frames'][i]['cut']
        assert i in cache['cuts']
        assert not any(s['start']<i<s['start']+len(s['points']) for s in cache['joint']+cache['spans'])
    def compare(report):
        m=report['motion']
        def crosses(a,b):return any(a<i<=b for i in edges)
        return dict(paths=sum(crosses(s['left'],s['right']) for s in m['spans']),
            movement=sum(crosses(s['start'],s['end']) for s in report['tracking']['movement']),
            control=sum(crosses(s['first'],s['last']) for s in report['control']['spans']),
            events=sum(crosses(s['first'],s['last']) for s in report['control']['events']),
            gaps=Counter(p['reason'] for p in m['unresolved']),
            all_events=len(report['control']['events']),live=len(m['live_samples']))
    before,after=map(compare,(old,data))
    print(before,after,flush=True)
    assert before['paths']==14 and not any(after[k] for k in ('paths','movement','control','events'))
    assert data['motion']['analysis_eligible'] is False
    write_view(data,LAB/'reset-review.html')
    save(LAB/'reset-comparison.json',dict(before=before,after=after,resets=resets))


if __name__=='__main__':run()
