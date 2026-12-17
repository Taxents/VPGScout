"""Selected diagnostic cases. These matches were used during development."""
import json
from math import dist
from pathlib import Path
from .baseline import LAB,digest,save
from .ball_data import source,read
from .exchange_review import audit
from .ball_timeline import decode


def masked_spikes(d):
    """Five interleaved folds keep all four flanks unchanged for each injected spike."""
    from .ball_timeline import boundaries_for,camera_estimates
    from math import ceil
    from statistics import median
    cuts=boundaries_for(d)
    diffs=[]
    injected=0
    for fold in range(5):
        path=list(d['ball'])
        for i in range(fold,len(path),5):
            if path[i] and path[i][2]>.90:
                path[i]=[-999,-999,.1]
                injected+=1
        for i,xy in camera_estimates(dict(d,ball=path),cuts).items():
            if path[i][0]==-999:
                diffs.append((dist(d['ball'][i][:2],xy),i))
    assert len({i for _,i in diffs})==len(diffs)
    diffs.sort()
    return dict(injected=injected,estimated=len(diffs),median_px=median(v for v,_ in diffs),
                p95_px=diffs[ceil(.95*len(diffs))-1][0],worst=diffs[-2:],
                reference='Withheld high-confidence camera detections, not independent human truth')


def cases(d,l,rows):
    labels=json.loads(Path(__file__).with_name('travel_labels.json').read_text(encoding='utf-8-sig'))
    assert labels['fixture']==d['match_id'] and d['fps']==6 and d['offset']==0
    assert [digest(source(i)) for i in (1,2)]==labels['sources']
    files=read('pilot.json')['files']
    def index(period,frame):
        file=files[period-1]
        assert file['fps']==30 and frame%5==0
        return round(file['offset_s']*6)+frame//5
    estimates=decode(d,l)['camera']['estimates']
    # Approximate visual centres in the 960 x 540 source, selected after seeing spikes.
    points=[]
    for period,frame,xy,radius in [(1,7530,[556,261],9),(1,12330,[564,201],9),
                                   (2,1445,[499,353],14),(2,13585,[221,343],12)]:
        i=index(period,frame)
        original=d['ball'][i][:2]
        assert dist(original,xy)>42 and dist(estimates[i],xy)<=radius
        points.append(dict(period=period,frame=frame,approximate=xy,tolerance_px=radius,
                           original=original,estimate=estimates[i]))
    assert len(estimates)==len(points)
    row,=[r for r in rows if r['first']==index(2,9920)]
    assert row['source']=='adjacent' and not row['overlaps'] and row['previous_team']=='AWAY'
    assert len(row['nearby'])>=2 and row['travel_to']==index(2,9935)
    assert row['contacts_between']==[[index(2,9935),'HOME']]
    assert row['arrival']==index(2,9945) and row['second_contact']==index(2,9950)
    return dict(sources=labels['sources'],masked=masked_spikes(d),spikes=points,period=2,frames_reviewed=[9916,9949],
        observation='Blue released alongside a white opponent. A different white player collected. Cause unknown.',
        approximate_release=[9921,9924],approximate_collection=[9934,9938],proposal=row)


def selected_labels(review):
    """Check time and team, including abstentions. Inputs were selected by earlier detectors."""
    from collections import Counter
    radar=review['match_id']==1658021
    name='control_labels.json' if radar else 'contact_labels.json'
    labels=json.loads(Path(__file__).with_name(name).read_text(encoding='utf-8-sig'))
    assert labels['match_id' if radar else 'fixture']==review['match_id']
    samples=labels['samples']+labels['fast_only'] if radar else labels['exchanges']
    ticks=[]
    for r in review['episodes']:
        if not r['play']:continue
        ticks.append((r['last'],r['team'],r['source'],r['status']))
        ticks.extend((t,team,'intervening','unresolved') for t,team in r['contacts_between'])
    for r in review['interruptions']:
        ticks.extend((t,r['opponent'],'brief','unresolved') for t in r['contacts'])
        ticks.append((r['last'],r['team'],'return','unresolved'))
    records=[]
    fps=review['fps']
    for t,team,*_ in sorted(samples):
        i=round((t-review['start'])*fps) if radar else t
        assert 0<=i<review['samples']
        near=sorted((abs(tick-i),tick,side,kind,status) for tick,side,kind,status in ticks if abs(tick-i)<=.5*fps)
        sides={p[2] for p in near}
        if team not in ('HOME','AWAY'):
            result='uncertain label' if team=='unknown' else 'negative with proposal' if near else 'negative clear'
        elif not near:result='missed'
        elif team not in sides:result='opposite only'
        elif len(sides)>1:result='mixed'
        else:result='matching candidate'
        records.append(dict(sample=i,expected=team,result=result,near=near))
    return dict(counts=dict(Counter(r['result'] for r in records)),examples=records)


def run():
    src=LAB/'radar-worker'/json.loads((LAB/'radar-worker.json').read_text())['run_id']
    results=[]
    for folder in (src,LAB/'gpu-sequence'):
        d=json.loads((folder/'camera-control.json').read_text())
        l=json.loads((folder/'lineup-control.json').read_text())
        a=audit(d,l)
        rows=a['episodes']
        assert sorted(r['event'] for r in rows if r['event'] is not None)==sorted(e['event'] for e in l['events'])
        assert all(r['decisive_winner'] is None and r['loss_responsibility'] is None for r in rows)
        leads=[r for r in rows if r['source']=='adjacent' and not r['overlaps']]
        item=dict(match_id=d['match_id'],counts=a['counts'],separate=len(leads),short=sum(bool(r['play']) for r in leads))
        item["brief"]=len(a["interruptions"])
        checked=selected_labels(a)
        print(item,checked["counts"])
        item["diagnostic"]=checked
        if d['match_id']==1653934:item['cases']=cases(d,l,rows)
        results.append(item)
    save(LAB/'exchange-audit.json',dict(method='Selected development examples only. No accuracy estimate.',fixtures=results))


if __name__=='__main__':run()
