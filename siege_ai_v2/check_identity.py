"""Audit player evidence on the live queue copy and replay archived full-detector readings."""
import json
from pathlib import Path
from .ball_data import read
from .baseline import LAB,save
from .camera_tracks import attach
from .check_control import audit
from .lineup_report import render
from .lineup_tracking import make_report
from .camera_stream import fingerprint
from .check_openings import CASES


def report(folder):
    raw=(folder/'lineup.html').read_text(encoding='utf8')
    return json.JSONDecoder().raw_decode(raw.split('const data=',1)[1])[0]


def check():
    labels=json.loads(Path(__file__).with_name('control_labels.json').read_text(encoding='utf8'))
    s=read('identity-screen.json')
    folder=(LAB/s['folder']).resolve()
    if not folder.is_relative_to((LAB/'.screens').resolve()):raise ValueError('Different output directory')
    screen=report(folder)
    old=read('live-worker.json')
    previous=LAB/'live-worker'/old['run_id']
    full=report(previous)
    if (s['camera']['model']!=fingerprint() or s['published'] or s['queue']!='QUEUED'
            or s['duplicate']!='IDLE' or s['source']!=labels['vod'] or s['fixture']!=labels['match_id']):
        raise ValueError('Unbound production run')
    for key in ('match_id','vod','players','clubs','model'):
        if full[key]!=screen[key]:raise ValueError('Full replay mismatch '+key)
    for key in ('frames','triangles','side','opening_s','start','fps','opening_mode'):
        if full['tracking'][key]!=screen['tracking'][key]:raise ValueError('Radar mismatch '+key)
    for key in ('slots','weak_reveals'):full['tracking'][key]=screen['tracking'][key]
    full.update(lobby=screen['lobby'],track_key=screen['track_key'])
    results={}
    for name,data,root in [('identity',screen,folder),('identity-full',full,previous)]:
        detail=json.loads((root/'camera-control.json').read_text(encoding='utf8'))
        marks=json.loads((root/'marker-links.json').read_text(encoding='utf8'))
        attach(data,detail,marks['cuts'])
        render(data,LAB/(name+'-lineup.html'),detail)
        players=data['review_players']
        ledger=data['control']
        if name=='identity' and (read(s['folder']+'/lineup-players.json')['players']!=players
                or read(s['folder']+'/lineup-control.json')!=ledger):raise ValueError('Nonrepeatable worker output')
        if len({p['vpg_user_id'] for p in players})!=11 or len(players)!=11:raise ValueError('Missing role')
        if [p['role'] for p in players if p.get('tentative')]!=['CAM']:raise ValueError('Unexpected tentative name')
        if any(z.get('marker',{}).get('role')=='CAM' for z in ledger['spans']):raise ValueError('CAM credit')
        rdm=next(p for p in players if p['role']=='RDM')
        if rdm['vpg_user_id']!=859189 or rdm['kickoff_check']['contact']!=111:raise ValueError('Wrong RDM')
        checks=audit(name,labels)
        stats={p['role']:dict(clear_radar=p['observations'],combined=p['combined_samples'],
                 segments=p['segments'],clips=len(p['clips']),controls=sum(c['kind']=='possible control' for c in p['clips']),
                 tentative=bool(p.get('tentative'))) for p in players}
        results[name]=dict(opening=data['kickoff_checks'],roles=stats,marker_checks=checks['marker_comparisons'],
            named=checks['named_control_spans'],supported=checks['after'],camera_model=detail['model'])
    openings=[]
    for mid,base,clubs,tags in CASES:
        info=read(f'stroke-handles-{mid}.json')
        b=read(f'layout-{mid}/burst.json')
        if not (b['source']==info['vod']==s['source'] and b['match_id']==info['match_id']==mid
                and info['offset']==base and info['clubs']==clubs):raise ValueError('Different lobby source')
        hi=make_report(b['rows'],b['fps'],info['lobby'],info['players'],b['start'],layout=b['layout'])
        rdm=next(slot for slot in hi['slots'] if slot['role']=='RDM')
        if rdm['uid']!=(855527 if mid==1665009 else 859189):raise ValueError('Carried identity between matches')
        if mid==1658021 and (rdm['symbol']!=14 or rdm['clear']<2):raise ValueError('Dense opening conflict')
        openings.append(dict(match_id=mid,rdm=rdm,exact=info['exact'],seconds=b['elapsed'],opening_s=hi['opening_s']))
    save(LAB/'identity-audit.json',dict(fixture=s['fixture'],source=s['source'],track_key=screen['track_key'],
        runs=results,openings=openings,method='Live screen plus reanalysis of archived full detector outputs on identical radar observations.'))


if __name__=='__main__':check()
