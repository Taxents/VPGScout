"""Count suspect regular ball labels without changing observations or scoring."""
import json
from .check_red_layout import ROOT,setup,page,save
from .replay_motion import distance


def audit():
    sym,_=setup()
    frames=page(ROOT/'decimal'/'motion.html')['tracking']['frames']
    result=json.loads((ROOT/'flight-transfer.json').read_text())
    bad={i for i,e in result['disagreements']}
    raw={i:f['ball'] for i,f in enumerate(frames) if f['ball']}
    assert len(raw)==result['raw'] and bad<=raw.keys()
    def flags(i):
        ball=raw[i]
        near=any(distance(ball,p)<2 for p in frames[i]['other'])
        isolated=not any(j in raw and distance(ball,raw[j])<=7.5 for j in (i-1,i+1))
        bright=any(p[4]>=180 and distance(ball,p)<1 and p[11]>=190 and p[12]>=200
                   for p in sym['paired'][2*i+1].tolist())
        return dict(near_opponent=near,isolated=isolated,bright_yellow=bright)
    labels={i:flags(i) for i in raw}
    def count(group):
        return dict(samples=len(group),**{k:sum(labels[i][k] for i in group) for k in flags(816)})
    report=dict(all=count(raw),disagreements=count(bad),examples={i:labels[i] for i in sorted(bad)})
    assert all(labels[i]['bright_yellow'] for i in (816,817,818))
    assert all(labels[i]['near_opponent'] for i in (682,683))
    save(ROOT/'red-ball-errors.json',report)
    print(report['all'],report['disagreements'])


if __name__=='__main__':audit()
