"""Audit missing roles on common samples separately from new gameplay."""
from .check_star_identity import page, LAB
from .baseline import save
from collections import Counter
import json
import shutil


def visible(data,i):
    tr,m=data['tracking'],data['motion']
    return {p[0] for p in tr['frames'][i]['team']+m['fills'].get(str(i),{}).get('team',[])}


def check():
    source=next((LAB/'hud-worker').glob('auto_1658021*'))/'lineup.html'
    prior=next((LAB/'handoff-worker').glob('auto_1658021*'))/'lineup.html'
    old,new=map(page,(prior,source))
    assert old['vod']==new['vod'] and old['tracking']['start']==new['tracking']['start']
    old_slots={s['symbol']:s['role'] for s in old['tracking']['slots']}
    assert old_slots=={s['symbol']:s['role'] for s in new['tracking']['slots']}
    meta=json.loads((LAB/'hud-worker.json').read_text())
    extra={i for a,b in meta['coverage']['scoreboard_fades'] for i in range(a,b)}
    original=set(old['motion']['live_samples'])
    assert not original & extra
    assert original | extra==set(new['motion']['live_samples'])
    gained,lost,recovered=Counter(),Counter(),Counter()
    for i in original:
        a,b=visible(old,i),visible(new,i)
        gained.update(old_slots[k] for k in b-a)
        lost.update(old_slots[k] for k in a-b)
    for i in extra:
        recovered.update(old_slots[k] for k in visible(new,i))
    assert gained.total()>lost.total()
    audit=dict(common=len(original),extra=len(extra),gained=gained,lost=lost,recovered=recovered,
               delta=gained.total()-lost.total(),added=recovered.total())
    print(audit)
    save(LAB/'hud-compare.json',audit)
    shutil.copyfile(source,LAB/'hud-review.html')


if __name__=='__main__':check()
