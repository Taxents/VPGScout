"""Audit development signals against stored camera controls, never independent truth."""
import json
from time import perf_counter
from math import hypot
from statistics import median
from .baseline import LAB,save
from .ball_timeline import decode,motion_votes


def agreement(guesses,owner):
    matched=guesses.keys()&owner.keys()
    return dict(compared=len(matched),agree=sum(guesses[i]==owner[i] for i in matched),
                disagree=sum(guesses[i]!=owner[i] for i in matched),outside_anchors=len(guesses)-len(matched))


def audit(data,d,ledger):
    owner={i:s['team'] for s in ledger['spans'] for i in s['samples']}
    baseline={}
    tr=data.get('tracking')
    if tr:
        for i,row in enumerate(tr['frames']):
            if not row['ball']:continue
            x,y=row['ball']
            distances=[]
            for kind,side in (('team',tr['side']),('other',1-tr['side'])):
                for p in row[kind]:
                    u,v=p[1:3] if kind=='team' else p[:2]
                    distances.append((hypot((u-x)*105/194,(v-y)*68/106),('HOME','AWAY')[side]))
            if distances:baseline[i]=min(distances)[1]
    times=[]
    for _ in range(5):
        start=perf_counter()
        result=decode(d,ledger)
        times.append(perf_counter()-start)
    cursor=0
    for a,b,state in result['intervals']:
        assert cursor==a and b>a
        for i in range(a,b):
            if i in owner:assert state==owner[i]
            else:assert state not in ('HOME','AWAY')
            if i in d['cuts']:assert i==a
        cursor=b
    assert cursor==len(d['live'])==sum(result['counts'].values())
    summary=dict(match_id=d['match_id'],control_key=ledger['control_key'],anchors=len(owner),
                 median_ms=round(1000*median(times),2),counts=result['counts'],travel=result['travel'])
    if tr:summary['nearest_radar']=agreement(baseline,owner)
    if d.get('feet'):
        from .ball_timeline import compact_motion
        compact=dict(d)
        feet=compact.pop('feet')
        compact['relative_motion']=compact_motion(compact,feet)
        assert decode(json.loads(json.dumps(compact)),ledger)==result
        summary['compact_matches']=True
        summary['motion_bytes']=len(json.dumps(compact['relative_motion'],separators=(',',':')))
        summary['feet_bytes']=len(json.dumps(feet,separators=(',',':')))
        inactive=set(d['stationary'])|{i for i,v in enumerate(d['live']) if not v}
        votes,_=motion_votes(d,set(d['cuts'])|inactive|{i+1 for i in inactive})
        summary['relative_motion']=agreement(votes,owner)
        picked={i for a,b,s in result['intervals'] if s.startswith('motion_') for i in range(a,b)}
        summary['new_spans']=[[a,b,s] for a,b,s in result['intervals'] if s.startswith('motion_')]
        assert not picked.intersection(owner)
    return summary


def native_windows(summary,detail):
    from pathlib import Path
    from .ball_data import source,read
    from .baseline import digest
    labels=json.loads(Path(__file__).with_name('travel_labels.json').read_text(encoding='utf-8-sig'))
    assert labels['fixture']==summary['match_id'] and detail['fps']==6 and detail['offset']==0
    inputs=read('pilot.json')['files']
    assert [digest(source(i)) for i in (1,2)]==labels['sources']
    results=[]
    for clip in labels['clips']:
        f=inputs[clip['period']-1]
        assert f['fps']==30
        def native(index):return round((index/detail['fps']-f['offset_s'])*30)
        lo,hi=clip['reviewed']
        candidates=[r for r in summary['travel'] if lo<=native(r['first'])<native(r['last'])<=hi]
        assert len(candidates)==1
        link=candidates[0]
        record=dict(period=clip['period'],reviewed=clip['reviewed'],note=clip['note'])
        for key in ('release','arrival'):
            assert link[key]==clip['side']
            a,b=clip[key]
            x,y=map(native,link[key+'_window'])
            anchor=native(link['first' if key=='release' else 'last'])
            record[key]=dict(native=[a,b],review_window=[x,y],anchor=anchor,anchor_inside=a<=anchor<=b,
                             overlaps=x<=b and y>=a)
            assert record[key]['overlaps']
        results.append(record)
    return results


def run():
    src=LAB/'radar-worker'/json.loads((LAB/'radar-worker.json').read_text())['run_id']
    results=[]
    for folder in (src,LAB/'gpu-sequence'):
        d=json.loads((folder/'camera-control.json').read_text())
        l=json.loads((folder/'lineup-control.json').read_text())
        data=json.JSONDecoder().raw_decode((folder/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
        assert data['control']['control_key']==l['control_key']
        r=audit(data,d,l)
        if d['match_id']==1653934:r['native_checks']=native_windows(r,d)
        print({k:v for k,v in r.items() if k not in ('travel','new_spans','control_key')})
        results.append(r)
    save(LAB/'ball-timeline-check.json',dict(method='Shared detector agreement on existing VPG observations. No independent accuracy or recall claim.',fixtures=results))


if __name__=='__main__':run()
