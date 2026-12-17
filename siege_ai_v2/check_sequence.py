"""Rebuild both reports from screened evidence and audit the labelled windows only."""
import json
from pathlib import Path
from .baseline import LAB,save
from .ball_data import read
from .check_control import audit
from .lineup_report import render
from .pilot_compare import reviewed_changes


def rebuild(folder,target,baseline):
    detail=read(folder+'/camera-control.json')
    old=read(baseline+'/lineup-control.json')
    html=(LAB/folder/'lineup.html').read_text(encoding='utf8')
    data=json.JSONDecoder().raw_decode(html.split('const data=',1)[1])[0]
    if detail.get('cue_version')!=1:raise ValueError('Rescreen with sequence cues enabled')
    render(data,LAB/(target+'.html'),detail)
    ledger=data['control']
    for k in ('match_id','vod','start','seconds','samples','totals'):
        if old[k]!=ledger[k]:raise ValueError('Unexpected change to '+k)
    for a,b in zip(old['events'],ledger['events'],strict=True):
        if any(a.get(k)!=b.get(k) for k in ('first','last','team','reason','gains','losses')):
            raise ValueError('Strict control changed')
    extra=ledger['sequence_totals']
    if extra['HOME']['gains']!=extra['AWAY']['losses'] or extra['HOME']['losses']!=extra['AWAY']['gains']:
        raise ValueError('Unbalanced team changes')
    rows=ledger['events']
    summary=dict(match_id=ledger['match_id'],strict=sum(not e['reason'] for e in rows),
                 proposals=len(rows),additional=[e['last'] for e in rows if e.get('sequence')],
                 withheld_outlets=[e['last'] for e in rows if e.get('outlet')],
                 responses=sum('response' in e for e in rows),
                 paths=sum(len(e['response']['paths']) for e in rows if 'response' in e),
                 player_changes=[dict(role=p['role'],vpg_user_id=p['vpg_user_id'],**p['exchanges'])
                         for p in data.get('review_players',[]) if any(p.get('exchanges',{}).values())])
    return detail,rows,summary


def verify():
    public=read('cues-screen.json')
    local=read('gpu-sequence.json')
    d,rows,siege=rebuild(public['folder'],'sequence-lineup',read('identity-screen.json')['folder'])
    labels=json.loads(Path(__file__).with_name('control_labels.json').read_text(encoding='utf-8-sig'))
    checked=audit('sequence',labels)
    for row,event in zip(checked['events'],rows,strict=True):
        row['sequence']=event.get('sequence',{}).get('method')
        if (row['sequence'] or not row['held']) and row['result']!='switch':
            raise ValueError('Changed reviewed decision at '+str(row['vod_s']))
    siege.update(events=checked['events'],wall_s=public['wall_s'],cues=public['camera']['cues'])
    d,rows,acg=rebuild('gpu-sequence','sequence-acg','gpu-contact')
    refs=json.loads(Path(__file__).with_name('contact_labels.json').read_text(encoding='utf-8-sig'))
    if refs['fixture']!=d['match_id'] or len(d['ball'])!=5838:raise ValueError('Different input')
    checked={t:side for t,side,_ in refs['exchanges']}
    checked.update({396:'AWAY',3451:'AWAY'})
    supported={e['last']:e['team'] for e in rows if not e['reason'] or 'sequence' in e}
    if supported!=checked:raise ValueError('Recheck ACG proposals against sampled footage')
    for key,subset in [('strict_reference',[e for e in rows if not e['reason']]),
                       ('combined_reference',[e for e in rows if e['last'] in supported])]:
        acg[key]=reviewed_changes(read('review.json'),[d['changes'][e['event']] for e in subset])
    acg.update(wall_s=local['wall_s'],cues=local['camera']['cues'],reserved_mib=local['reserved_mib'])
    save(LAB/'sequence-audit.json',dict(method='Development proposals and four earlier reference regains. Not independent validation.',
        siege=siege,acg=acg))
    print('ACG matches',acg['combined_reference']['matched'],'of',acg['combined_reference']['reviewed'])
    print('Siege',siege['strict'],siege['additional'],siege['responses'],siege['paths'])


if __name__=='__main__':verify()

