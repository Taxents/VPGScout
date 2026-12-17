"""Fixture controls for both clocks and playback after quarantining an excursion."""
import json
from .baseline import LAB,save
from .check_star_identity import page
from .check_interleaved import inputs
from .track_outliers import excursions
from .classic_radar import LABELS
from .lineup_report import write_view
from .replay_motion import distance
from collections import Counter


def check():
    folder=next((LAB/'reset-worker').glob('auto_1658021*'))
    previous=page(folder/'lineup.html')
    _,d,raw,temp=inputs()
    shifts={}
    for a,b in [(18,0),(-18,0),(0,18),(0,-18),(0,0)]:
        tr=previous['tracking']
        held=excursions(tr,d['live'],previous['motion']['boundaries'],raw[a:]+raw[:a],temp[b:]+temp[:b],LABELS)
        times=[h['readings'][0][0] for h in held]
        shifts[str((a,b))]=times
        assert times==([] if a or b else [2983,3313,3335]),shifts
    current=LAB/'excursion-worker'/folder.name
    report=page(current/'lineup.html')
    assert report['tracking']['frames']==tr['frames']
    assert report['motion']['analysis_eligible'] is False
    assert report['camera']['radar_resets']==previous['camera']['radar_resets']
    def stats(r):
        m=r['motion']
        return dict(gaps=Counter(g['reason'] for g in m['unresolved']),
            control=len(r['control']['events']),live=len(m['live_samples']))
    results=[]
    for h in held:
        t,p=h['readings'][0]
        k=h['symbol']
        fill=[v for v in report['motion']['fills'].get(str(t),{}).get('team',[]) if v[0]==k]
        assert not fill or len(fill)==1 and fill[0][4]==0 and distance(p[1:],fill[0][1:])>=5
        results.append(dict(frame=t,symbol=k,withheld=p[1:3],estimate=fill))
    out=dict(controls=shifts,results=results,before=stats(previous),after=stats(report))
    print(out)
    save(LAB/'excursion-comparison.json',out)
    write_view(report,LAB/'excursion-review.html')


if __name__=='__main__':check()
