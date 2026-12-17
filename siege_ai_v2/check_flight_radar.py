"""Audit an isolated VPG worker run, including masked positions and player-credit safety."""
import json,sys
import numpy as np
from .baseline import LAB,APP,save
from .check_star_identity import page
from .flight_radar import proposals,path_checks,distance
from .ball_timeline import boundaries_for
from .cross_view_motion import project_marks
from .paired_ball import views


def load(tag):
    root=next((LAB/(tag+'-worker')).glob('auto_1658021*'))
    return page(root/'lineup.html'),json.loads((root/'camera-control.json').read_text())


def positions(data):
    m=data['motion']
    return {i:p for i,f in enumerate(data['tracking']['frames']) if str(i) not in m.get('withheld_ball_jumps',{}) and
        (p:=m['ball_conflicts'].get(str(i)) or f['ball'] or m['fills'].get(str(i),{}).get('ball'))}


def metrics(data):
    m=data['motion']
    pos=positions(data)
    cuts=set(m['boundaries'])
    pairs=list(zip(sorted(pos),sorted(pos)[1:]))
    gaps=[j-i-1 for i,j in pairs if j-i>1 and not any(k in cuts for k in range(i+1,j+1))]
    jumps=[j for i,j in pairs if j==i+1 and j not in cuts and distance(pos[i],pos[j])>7.5]
    return dict(samples=len(pos),gaps=len(gaps),long=sum(n>6 for n in gaps),jumps=jumps)


def rows(name):
    z=np.load(LAB/(name+'.npz'))
    if name=='paired-radar':
        meta=json.loads(str(z['metadata']))
        assert (meta['vod'],meta['match'],meta['start'],meta['camera_fps'])==('2954983023',1658021,4970,6)
    else:
        from .check_paired_radar import fixture
        base,_=fixture()
        assert str(z['vod'])=='2954983023' and str(z['track_key'])==base['track_key']
    assert len(z['offsets'])==10801
    return np.split(z['points'],z['offsets'][1:-1])


def masked(data,d):
    tr=data['tracking']
    raw={i:f['ball'] for i,f in enumerate(tr['frames']) if f['ball']}
    hidden=dict(tr,frames=[dict(f,ball=None) for f in tr['frames']])
    primary=[v[v[:,3]>=180] if j%2 else v for j,v in enumerate(rows('paired-radar'))]
    temporal=rows('interleaved')
    other={}
    project_marks(hidden,d,primary,ball_views=other)
    view=views(dict(data,tracking=hidden),d,other)
    cuts=boundaries_for(d)|set(data['motion']['boundaries'])
    q=path_checks(proposals(primary,temporal,view,cuts),view,cuts)
    err={i:distance(raw[i],q[i][1]) for i in sorted(raw.keys()&q.keys())}
    return dict(raw=len(raw),matched=len(err),p50_p95_p99=np.percentile(list(err.values()),[50,95,99]).round(3).tolist(),
                disagreements=[[i,round(e,2)] for i,e in err.items() if e>2.5])


def audit():
    prior,old=load('opening')
    tag='blackout' if '--latest' in sys.argv else 'flight-final' if '--clean' in sys.argv else 'flight'
    data,d=load(tag)
    assert (data['vod'],data['tracking']['start'],data['match_id'])==('2954983023',4970,1658021)
    assert data['tracking']['frames']==prior['tracking']['frames']
    assert d['live']==old['live'] and d['ball']==old['ball']
    blocked={p['sample'] for p in d['flight_checks']}
    contacts=[i for i in sorted(blocked) if old['contacts'][i]]
    assert {583,584,585}<=set(contacts)
    assert not any(d['contacts'][i] or d['contact_points'][i] for i in blocked)
    assert not any(blocked.intersection(s['samples']) for s in data['control']['spans'])
    assert not data['motion']['analysis_eligible']
    assert all(positions(data).get(i) for i in range(583,594))
    assert all(positions(data)[i][1]>50 for i in range(583,594))
    result=dict(before=metrics(prior),after=metrics(data),flight_samples=len(blocked),
                withdrawn=contacts,masked=masked(data,d),added=data['motion']['staggered_ball_samples'])
    if tag!='flight':
        result.update(replaced=list(data['motion']['flight_disputes']),hidden=list(data['motion']['withheld_ball_jumps']))
        assert not result['after']['jumps'],result
    print(result)
    save(LAB/(tag+'-check.json'),result)
    assert not set(result['after']['jumps'])-set(result['before']['jumps'])
    from .lineup_report import write_view
    write_view(data,LAB/(tag+'-review.html'))


if __name__=='__main__':audit()
