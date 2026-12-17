"""Audit the new evidence against saved proposals, independent of the queue."""
import json
from pathlib import Path
from .ball_data import read
from .baseline import LAB,save
from .check_control import audit
from .check_transfer_ball import source,changed
from .camera_stream import fingerprint
from .replay_markers import replay
from .lineup_report import render
from .pilot_compare import reviewed_changes


def validate():
    def labels(name):
        return json.loads(Path(__file__).with_name(name+'.json').read_text(encoding='utf-8-sig'))
    reference=labels('contact_labels')
    folder=LAB/'gpu-contact'
    production=read('gpu-contact/camera-control.json')
    replayed=read('contact-trial/guarded.json')
    if (production['model']!=fingerprint() or production['match_id']!=reference['fixture']
            or production.keys()!=replayed.keys()
            or any(production[k]!=replayed[k] for k in production if k!='model')):
        raise ValueError('Different model, replay or production predictions')
    data=json.JSONDecoder().raw_decode((folder/'lineup.html').read_text(encoding='utf8').split('const data=',1)[1])[0]
    render(data,LAB/'contact-lineup.html',production)
    control=data['control']
    review=read('review.json')
    reviewed={(t,side) for t,side,_ in reference['exchanges']}
    categories={}
    for label,events in [
        ('all',control['events']),
        ('movement',[e for e in control['events'] if not e['reason']]),
        ('contested',[e for e in control['events'] if e.get('occluded_exchange')])]:
        if label!='all' and any((e['last'],e['team']) not in reviewed for e in events):
            raise ValueError('Unreviewed change in '+label)
        if label=='contested' and any(not e['reason'] or 'gains' in e or 'losses' in e for e in events):
            raise ValueError('Contested samples credited')
        categories[label]=reviewed_changes(review,[production['changes'][e['event']] for e in events])
    replay(guarded=True)
    s=read('guarded-screen.json')
    after=read(s['folder']+'/camera-control.json')
    a=source()[0]
    transfer=reference['transfer']
    if (s['match_id']!=transfer['fixture'] or s['source']!=transfer['vod'] or after['model']!=fingerprint()
        or after['fps']!=a['fps'] or after['offset']!=a['offset'] or after['live']!=a['live']):
        raise ValueError('Different transfer source or model')
    added=changed(after['ball'],a['ball'])
    removed=changed(a['ball'],after['ball'])
    if set(transfer['preserve_ball'])&set(removed) or set(transfer['avoid_additions'])&set(added):
        raise ValueError('Prior HUD or boot regression')
    if sorted(after.get('supplemental',[]))!=added:
        raise ValueError('Unexpected transfer replacements')
    result=audit('guarded',labels('control_labels'))
    if result['after'].get('unknown') or result['after'].get('no switch'):
        raise ValueError('Unclear change counted')
    roles={}
    for player in read('guarded-lineup-players.json')['players']:
        phases=player['phase_zones']
        samples=[i for z in phases.values() for cell in z['cells'] for i in cell]
        observations={i for cell in player['zones']['cells'] for i in cell}
        if len(set(samples))!=len(samples) or not set(samples)<=observations:
            raise ValueError('Duplicated or unobserved player sample')
        roles[player['role']]={k:v['total'] for k,v in phases.items()}
    save(LAB/'contact-audit.json',dict(acg=categories,siege=result,phase_samples=roles,
        added=added,removed=removed,model=after['model'],source=transfer['vod']))
    print('Additional sightings',added,'Removed',removed,'Phase samples',roles)


if __name__=='__main__':validate()
