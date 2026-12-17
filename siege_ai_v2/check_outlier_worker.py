"""Audit rejected identity samples against the preceding isolated queue run."""
from .check_interleaved import LAB,measure,save,write_view,json,Counter
from .check_star_identity import page


def run():
    folder=next((LAB/'outlier-worker').glob('auto_1658021*'))
    previous=LAB/'interleaved-worker'/folder.name
    data=page(folder/'lineup.html')
    old=page(previous/'lineup.html')
    tr=data['tracking']
    held,=tr['rejected_tracks']
    assert held['symbol']==13 and held['left']==3130 and held['right']==3148
    assert len(held['readings'])==6 and len(held['support'])>=4
    for i,p in held['readings']:
        assert p in old['tracking']['frames'][i]['team']
        old['tracking']['frames'][i]['team'].remove(p)
    assert tr['frames']==old['tracking']['frames']
    assert old['track_key']!=data['track_key']
    d=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))
    assert (folder/'camera-control.json').read_bytes()==(previous/'camera-control.json').read_bytes()
    def compare(name):
        return [json.loads((f/name).read_text(encoding='utf8')) for f in (previous,folder)]
    before,after=compare('lineup-control.json')
    for key in ('track_key','control_key'):
        assert before.pop(key)!=after.pop(key)
    assert before==after
    before,after=compare('lineup-players.json')
    changes=[(x,y) for x,y in zip(before['players'],after['players']) if x!=y]
    assert len(before['players'])==len(after['players'])==11
    (x,y),=changes
    assert x['role']==y['role']=='GK'
    for key,n in [('combined_samples',5),('observations',5),('segments',1)]:
        assert x.pop(key)-y.pop(key)==n
    assert x==y
    m=data['motion']
    assert m['analysis_eligible'] is False
    metrics=measure(data,d,m)
    gaps=m['unresolved']
    assert sum(v['interruptions'] for v in metrics.values())==len(gaps)
    for i in range(3131,3148):
        for p in m['fills'].get(str(i),{}).get('team',[]):
            assert p[0]!=13 or p[1]<30
    result=dict(current=metrics,held=held,reasons=Counter(g['reason'] for g in gaps))
    print(len(gaps),metrics['GK'],metrics['RCB'],result['reasons'])
    write_view(data,LAB/'outlier-review.html')
    save(LAB/'outlier-audit.json',result)


if __name__=='__main__':run()
