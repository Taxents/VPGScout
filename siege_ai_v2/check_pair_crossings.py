"""Inject a different simultaneous marker at the far end of each hidden interval."""
from collections import Counter
import json
from .baseline import LAB,save
from .replay_motion import tracks
from .bridge_competition import wins
from .replay_motion import anonymous_continuity,distance,stable_flanks,between,curve


def test_bridge(path,i,j):
    if distance(path[i],path[j])>1.1+2*(j-i):return False
    if not anonymous_continuity(path,i,j,6):return False
    if j-i<=4:return True
    if not stable_flanks(path,i,j,6):return False
    return all(distance(curve(path,i,j,k),between(path[i],path[j],(k-i)/(j-i)))<=.8
               for k in range(i+1,j))


def evaluate(data):
    result={k:Counter() for k in range(1,7)}
    tr=data['tracking']
    assert tr['fps']==6 and data['match_id']==1658021
    paths=list(tracks(tr,'team',.9).values())
    for gap,c in result.items():
        for a in paths:
                for i in a:
                    j=i+gap+1
                    if not all(k in a for k in range(i-2,j+3)):continue
                    for b in paths:
                        if a is b or i not in b or not all(k in b for k in range(i-2,j+3)):continue
                        if min(distance(a[k],b[k]) for k in range(i,j+1))>6:continue
                        c['close']+=1
                        if min(distance(a[k],b[k]) for k in (i,j))<3:continue
                        c['eligible']+=1
                        good=test_bridge(a,i,j)
                        swapped={k:(a if k<=i else b)[k] for k in (i-2,i-1,i,j,j+1,j+2)}
                        bad=test_bridge(swapped,i,j)
                        c['competitive_correct']+=int(good and wins(a,a,i,j,[a,b],[a,b]))
                        c['competitive_swapped']+=int(bad and wins(a,b,i,j,[a,b],[a,b]))
                        c['correct_pass']+=int(good)
                        c['swapped_pass']+=int(bad)
                        c['both_pass']+=int(good and bad)
                        c['only_swapped_pass']+=int(bad and not good)
    return result


if __name__=='__main__':
    page=next((LAB/'paired-worker').rglob('lineup.html')).read_text(encoding='utf8')
    source=json.JSONDecoder().raw_decode(page.split('const data=',1)[1])[0]
    report=evaluate(source)
    from .replay_motion import build
    from unittest.mock import patch
    detail=json.loads(next((LAB/'paired-worker').rglob('camera-control.json')).read_bytes())
    with patch('siege_ai_v2.replay_motion.wins',return_value=True):
        before=build(source,detail)
    after=build(source,detail)
    actual=dict(before=before['counts'],after=after['counts'],ambiguous=after['ambiguous_other_gaps'])
    print(actual)
    save(LAB/'pair-crossings.json',dict(injected=report,replay=actual))
    for k,v in report.items():print(k,dict(v))
