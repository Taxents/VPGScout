"""Real-source perturbations and independent review file on numerical observations."""
from contextlib import closing
import json
from statistics import median
import numpy as np
from .baseline import LAB,read,save
from .lobby import roster
from .star_identity import identify,sightings,matches_at_frames
from .lineup_report import write_view


def page(path):
    return json.JSONDecoder().raw_decode(path.read_text(encoding='utf8').split('const data=')[1])[0]


def run():
    path=next((LAB/'solo-integrated').glob('auto_1664581*/lineup.html'))
    data=page(path)
    pair=page(path.with_name('pair-review.html'))
    s=json.loads((LAB/'star-capture.json').read_bytes())
    p=np.load(LAB/'solo-stream.npz')
    raw=np.split(p['points'],p['offsets'][1:-1])
    marks=s['rows']
    assert len(raw)==len(marks)==6084
    assert data['vod']==s['vod']==p['vod'] and s['mid']==data['match_id']
    assert s['start']==data['solo']['start']==p['start'] and p['hz']==s['fps']==6
    frames=data['solo']['frames'][:len(raw)]
    with closing(read()) as conn:players=roster(conn,s['mid'],data['clubs'])
    slots=[dict(uid=v['vpg_user_id'],role=v['role'],exact_times=v['times'],exact_reads=len(v['times']))
           for v in pair['lobbies'][0]['slots']]
    card=dict(side=pair['views'][0]['side'],slots=slots)
    identity=identify(players,card,[(i,*a[1]) for i,a in s['hud'] if i%60==24],s['start'])
    assert identity and identity['uid']==377647
    selected=sightings(identity,marks,raw,frames)
    assert selected and selected['colour']==11
    hits=selected['sightings']
    assert min(h['i'] for h in hits)<2700 and max(h['i'] for h in hits)>3250
    shifts={}
    for offset in (-60,-30,-12,-6,0,6,12,30,60):
        # Exclude ends, never wrap a sample back to the other half.
        start=max(0,-offset)
        end=min(len(raw),len(raw)-offset)
        def shifted(seq):
            return [[]]*start+seq[start+offset:end+offset]+[[]]*(len(seq)-end)
        masked=[[]]*start+marks[start:end]+[[]]*(len(raw)-end)
        _,result=matches_at_frames(identity,masked,shifted(raw),shifted(frames))
        shifts[offset]=len(result)
    assert shifts[0]==len(hits) and max(v for k,v in shifts.items() if k)*3<len(hits)
    wrong={}
    for other in range(4,15):
        if other==selected['colour']:continue
        # Swap class IDs only on radar. Preserve geometry and confidence.
        fake=[]
        for row in raw:
            b=row.copy()
            b[row[:,6]==11,6]=other
            b[row[:,6]==other,6]=11
            fake.append(b)
        wrong[other]=len(matches_at_frames(identity,marks,fake,frames)[1])
    summary=dict(match=s['mid'],identity=identity,shifts_frames=shifts,swaps=wrong,
                 matched=len(hits),median_px=median(h['error'] for h in hits),
                 first=sum(h['i']<2700 for h in hits),second=sum(h['i']>3250 for h in hits))
    print(summary)
    save(LAB/'star-controls.json',summary)
    data['solo']['selected']=selected
    write_view(data,LAB/'star-review.html')


if __name__=='__main__':run()
