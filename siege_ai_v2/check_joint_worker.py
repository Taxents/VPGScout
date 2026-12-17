from .check_star_identity import page,LAB
from .baseline import digest,save
from .check_trajectory import measure
from collections import Counter
import json,shutil


def run():
    folder=next((LAB/'joint-worker').glob('auto_1658021*'))
    previous=LAB/'visibility-worker'/folder.name
    for name in ['camera-control.json','lineup-control.json','lineup-players.json','match-evidence.json']:
        assert digest(previous/name)==digest(folder/name),name
    data=page(folder/'lineup.html')
    old=page(previous/'lineup.html')
    assert old['tracking']==data['tracking'] and data['track_key']==old['track_key']
    d=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))
    m=data['motion']
    assert m['analysis_eligible'] is False
    spans=[s for s in m['spans'] if s['method']=='joint camera radar']
    assert len(spans)==m['joint_windows']
    print([(s['key'][0],s['first_fill'],s['last_fill']) for s in spans])
    before=measure(old,d,old['motion'])
    after=measure(data,d,m)
    total=sum((Counter(v) for v in after.values()),Counter())
    gained=sum(s['last_fill']-s['first_fill']+1 for s in spans)
    assert total['visible']==sum(v['visible'] for v in before.values())+gained
    assert total['interruptions']==len(m['unresolved'])
    print(total,gained,after['RCB'])
    save(LAB/'joint-worker-audit.json',dict(before=before,after=after,total=total,gained=gained,spans=spans))
    shutil.copyfile(folder/'lineup.html',LAB/'joint-review.html')


if __name__=='__main__':run()
