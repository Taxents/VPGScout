"""Re-evaluate saved marker readings without downloading or decoding the archive again."""
from pathlib import Path
import json
from .ball_data import read
from .baseline import LAB,save,digest
from .lineup_report import mark_contacts,render
from .movement import describe,transition_evidence


def replay(worker=False,guarded=False):
    if worker:
        s=read('live-worker.json')
        s.update(start=s['offset'],frames=5400)
        root=LAB/'live-worker'
        folder=(root/s['run_id']).resolve()
    else:
        s=read('guarded-screen.json' if guarded else 'live-screen.json')
        root=LAB/'.screens'
        folder=(LAB/s['folder']).resolve()
    if not folder.is_relative_to(root.resolve()):raise ValueError('Different source directory')
    raw=(folder/'lineup.html').read_text(encoding='utf8')
    data=json.JSONDecoder().raw_decode(raw.split('const data=',1)[1])[0]
    tracking=data['tracking']
    links=json.loads((folder/'marker-links.json').read_text(encoding='utf8'))
    detail=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))
    if not (data['match_id']==s['match_id']==links['match_id']==detail['match_id'] and
            data['vod']==s['source'] and tracking['fps']==links['fps']==detail['fps'] and
            tracking['start']==links['start']==s['start']==detail['offset'] and
            len(tracking['frames'])==len(detail['contacts'])==s['frames']):
        raise ValueError('Timeline mismatch')
    for i,k,q,x,y in links['marks']:
        if detail['contacts'][i]!=('HOME','AWAY')[tracking['side']] or not detail['contact_points'][i]:
            raise ValueError('Unobserved contact')
    mark_contacts(data,links['marks'],links['cuts'])
    if data['camera'].get('kit_basis') not in ('scoreboard','reviewed'):raise ValueError('Unbound kits')
    from .camera_tracks import attach
    attach(data,detail,links['cuts'])
    describe(tracking,detail['contacts'])
    tracking['transitions']=transition_evidence(tracking,detail['changes'],links['cuts'])
    data['summary']['transition_examples']=len(tracking['transitions'])
    prefix='guarded-' if guarded else ('full-' if worker else 'live-')
    render(data,LAB/(prefix+'lineup.html'),detail)
    report=dict(summary=data['summary'],basis=digest(folder/'marker-links.json'),key=data['track_key'],
                match_id=s['match_id'],source=s['source'],windows=tracking['contact_windows'],
                camera_only=tracking['marker_only'])
    save(LAB/((prefix if guarded or worker else '')+'marker-replay.json'),report)
    print(report['summary'])
    return data


def compare():
    fast=replay()
    full=replay(worker=True)
    if fast['track_key']!=full['track_key']:raise ValueError('Different tracking basis')
    def pairs(a,b,window):
        used=set()
        found=[]
        for t,k in sorted(a):
            for j,(u,l) in enumerate(b):
                if j not in used and l==k and abs(t-u)<=window:
                    found.append([t,u,k])
                    used.add(j)
                    break
        return dict(fast=len(a),full=len(b),matched=len(found),pairs=found)
    changes,roles=[],[]
    for data in (fast,full):
        changes.append([(e['vod_s'],e['team']) for e in data['camera']['events']])
        tr=data['tracking']
        roles.append([(round(tr['start']+w['start']/tr['fps'],3),w['symbol']) for w in tr['contact_windows']])
    summary=dict(match_id=full['match_id'],source=full['vod'],track_key=full['track_key'],
                 changes=pairs(*changes,1.),marker_windows=pairs(*roles,.5),
                 method='One-to-one agreement only. Same team within 1 s or same colour within 0.5 s.')
    save(LAB/'detector-comparison.json',summary)
    print(summary['changes']['matched'],summary['marker_windows']['matched'])


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--compare',action='store_true')
    parser.add_argument('--guarded',action='store_true')
    args=parser.parse_args()
    if args.compare:compare()
    else:replay(guarded=args.guarded)
