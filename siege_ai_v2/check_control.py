"""Reproduce the candidate-window audit. These checks are not a match recall estimate."""
from collections import Counter
import json
from pathlib import Path
from .baseline import LAB,save
from .ball_data import read
from .pilot_compare import reviewed_changes


def audit(name,labels):
    ledger=read(name+'-lineup-control.json')
    players=read(name+'-lineup-players.json')
    if not (ledger['match_id']==players['match_id']==labels['match_id'] and
            ledger['vod']==players['vod']==labels['vod'] and ledger['start']==4970 and ledger['fps']==6
            and ledger['track_key']==players['track_key'] and sum(ledger['samples'].values())==5400):
        raise ValueError('Different source or sample count')
    refs=labels['samples']+labels['fast_only']
    used=set()
    rows=[]
    for e in ledger['events']:
        options=[(abs(t-e['vod_s']),j) for j,(t,label,k,note) in enumerate(refs)
                 if j not in used and abs(t-e['vod_s'])<=1]
        if not options:raise ValueError('Unlabelled proposal at '+str(e['vod_s']))
        _,j=min(options)
        used.add(j)
        t,label,k,note=refs[j]
        rows.append(dict(vod_s=e['vod_s'],reference_s=t,side=e['team'],label=label,
                         result='switch' if label==e['team'] else label,held=e['reason']))
    accepted=[r for r in rows if not r['held']]
    total=ledger['totals']
    if (total['AWAY']['gains']!=total['HOME']['losses'] or total['HOME']['gains']!=total['AWAY']['losses']
            or sum(v['gains'] for v in total.values())!=len(accepted)):
        raise ValueError('Inconsistent changes')
    checks=dict(labels['marker_checks'])
    named=[(s['first'],s['marker']['symbol']) for s in ledger['spans'] if s.get('marker',{}).get('vpg_user_id')]
    comparisons=[(i,k,checks[i]) for i,k in named if i in checks]
    if any(k!=ref for _,k,ref in comparisons):raise ValueError('Marker reading disagrees with footage')
    result=dict(proposals=len(rows),retained=len(accepted),before=Counter(r['result'] for r in rows),
                after=Counter(r['result'] for r in accepted),team_totals=total,
                seconds=ledger['seconds'],additional_samples={p['role']:p['extra_samples'] for p in players['players']},
                named_control_spans=len(named),marker_comparisons=comparisons,events=rows)
    print(name,result['before'],result['after'],len(comparisons),'colour checks',result['additional_samples'])
    return result


def compare():
    labels=json.loads(Path(__file__).with_name('control_labels.json').read_text(encoding='utf-8-sig'))
    result=dict(method=labels['method'],url=labels['url'],match_id=labels['match_id'],
                fast=audit('live',labels),full=audit('full',labels))
    if read('live-lineup-control.json')['control_key']==read('full-lineup-control.json')['control_key']:
        raise ValueError('Different detectors share a review key')
    acg=LAB/'gpu-auto-kit'/'lineup-control.json'
    if acg.is_file():
        other=json.loads(acg.read_text(encoding='utf8'))
        detail=read('gpu-auto-kit/camera-control.json')
        if other['match_id']!=1653934 or len(detail['ball'])!=5838:raise ValueError('Different local pilot')
        for category,changes in [('all',detail['changes']),('retained',[detail['changes'][e['event']]
                for e in other['events'] if not e['reason']]),
                ('indicator_review',[detail['changes'][e['event']] for e in other['events']
                    if e['reason'] and e.get('indicator_samples')])]:
            stats=reviewed_changes(read('review.json'),changes)
            result['pilot_'+category]=stats
            print('ACG PCS',category,stats['predictions'],stats['matched'],'/',stats['reviewed'])
    save(LAB/'control-audit.json',result)


if __name__=='__main__':compare()

