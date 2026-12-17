"""Audit the automatic worker product before checking it in Chrome."""
from .check_star_identity import page,LAB
from .baseline import digest
import json,shutil


def run():
    folder=next((LAB/'visibility-worker').glob('auto_1658021*'))
    previous=LAB/'outlier-worker'/folder.name
    for name in ['camera-control.json','lineup-control.json','lineup-players.json','match-evidence.json']:
        assert digest(previous/name)==digest(folder/name),name
    data=page(folder/'lineup.html')
    old=page(previous/'lineup.html')
    assert old['tracking']==data['tracking'] and data['track_key']==old['track_key']
    live=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))['live']
    m=data['motion']
    assert m['live_samples']==[i for i,v in enumerate(live) if v]
    assert m['analysis_eligible'] is False
    assert len(m['unresolved'])==len(old['motion']['unresolved'])
    extra=set(m['replacements'])-set(old['motion']['replacements'])
    print('Additional corrections',sorted(map(int,extra)))
    print('Gaps',len(m['unresolved']))
    shutil.copyfile(folder/'lineup.html',LAB/'visibility-review.html')


if __name__=='__main__':run()
