"""Source-bound, reversible review overlays. Never mutate model or league records."""
from collections import Counter
import hashlib
import json

ROLES=('collector','challenger','previous')
ACTIONS={'POSSESSION_WON':'team','POSSESSION_LOST':'previous_team'}


def action_links(ledger,events):
    controls={e['event']:e for e in ledger['events']}
    links={}
    seen=set()
    for e in events:
        side=ACTIONS.get(e.get('action'))
        if not side:continue
        row=controls.get(e.get('control_event'))
        if (row is None or e.get('control_key')!=ledger['control_key'] or e['team']!=row[side]
                or e['vod_s']!=row['vod_s'] or e['event_id'] in links
                or (row['event'],side) in seen):
            raise ValueError('Unbound possession action')
        seen.add((row['event'],side))
        links[e['event_id']]=row['event']
    return links


def basis(log):
    people=[dict(uid=p['uid'],team=p['team'],name=p['name']) for p in log['players']]
    changes=[dict(event=c['event'],first=c['interval'][0],last=c['interval'][1],
                  team=c['team'],previous_team=c['previous_team']) for c in log['changes']]
    links=log['contact_links']
    body=dict(schema=1,match=log['match_id'],control=log['control_key'],tracking=log['track_key'],
              start=log['start_s'],fps=log['fps'],samples=log['samples'],people=people,changes=changes,
              links=sorted((int(k),v) for k,v in links.items()))
    if (not (body['tracking'] or log.get('source')=='camera') or not body['control'] or len({c['event'] for c in changes})!=len(changes)
            or any({c['team'],c['previous_team']}!={'HOME','AWAY'} or
                   not 0<=c['first']<c['last']<body['samples'] for c in changes)):
        raise ValueError('Invalid correction source')
    raw=json.dumps(body,sort_keys=True,allow_nan=False,separators=(',',':'))
    return dict(key=hashlib.sha256(raw.encode()).hexdigest(),changes=changes,links=links)


def camera_log(ledger,players):
    if ledger.get('track_key'):raise ValueError('Use the linked player log for radar')
    return dict(schema=1,status='review only',source='camera',match_id=ledger['match_id'],
                control_key=ledger['control_key'],track_key=None,start_s=ledger['start'],fps=ledger['fps'],
                samples=sum(ledger['samples'].values()),event_index={},contact_links={},
                players=[dict(uid=p.get('uid'),name=p['name'],team=('HOME','AWAY')[p['side']],events=[])
                         for p in players if p.get('side') in (0,1)],
                changes=[dict(event=e['event'],team=e['team'],previous_team=e['previous_team'],
                             interval=[e['first'],e['last']]) for e in ledger['events']])


def project(log,document):
    binding=basis(log)
    if (document.get('schema')!=1 or document.get('key')!=binding['key'] or
            not isinstance(document.get('history'),list) or len(document['history'])>2000):
        raise ValueError('Different report or invalid history')
    roster=Counter(p['uid'] for p in log['players'])
    members={p['uid']:p['team'] for p in log['players'] if p['uid'] and roster[p['uid']]==1}
    changes={r['event']:r for r in binding['changes']}
    active={}
    for n,item in enumerate(document['history'],1):
        if (not isinstance(item,dict) or set(item)!={'revision','event','decision','reason',*ROLES}
                or type(item['revision']) is not int or item['revision']!=n or type(item['event']) is not int
                or item['event'] not in changes or item['decision'] not in ('gain','unclear','retained','loose','restart','restore')
                or not isinstance(item['reason'],str) or not item['reason'].strip() or len(item['reason'])>500):
            raise ValueError('Invalid revision')
        e=item['event']
        for role in ROLES:
            uid=item[role]
            side=changes[e]['previous_team' if role=='previous' else 'team']
            if uid is not None and (item['decision']!='gain' or type(uid) is not int
                    or not 0<uid<2**53 or members.get(uid)!=side):
                raise ValueError('Invalid contact participant')
        if item['decision']=='restore':active.pop(e,None)
        else:active[e]=item
    entries={uid:[] for uid in members}
    links={int(k):v for k,v in binding['links'].items()}
    actions={int(k):a for k,(_,a) in log['event_index'].items()}
    for p in log['players']:
        for k in p['events']:
            if actions[k] in ACTIONS and k not in links:raise ValueError('Missing contact link')
    for e,item in sorted(active.items()):
        for role in ROLES:
            uid=item[role]
            if uid is not None:
                at=changes[e]['first' if role=='previous' else 'last']
                entries[uid].append([at,role,e])
    players=[]
    for p in log['players']:
        manual=sorted(entries.get(p['uid'],[]))
        players.append(dict(uid=p['uid'],team=p['team'],name=p['name'],
            model_events=[k for k in p['events'] if links.get(k) not in active],
            reviewed=manual,counts={role:sum(v[1]==role for v in manual) for role in ROLES}))
    teams={side:dict(gained=[],lost=[]) for side in ('HOME','AWAY')}
    for k,item in sorted(active.items()):
        if item['decision']=='gain':
            teams[changes[k]['team']]['gained'].append(k)
            teams[changes[k]['previous_team']]['lost'].append(k)
    return dict(schema=1,key=binding['key'],match_id=log['match_id'],revision=len(document['history']),teams=teams,
                status='review only',action_eligible=False,players=players,
                decisions=[active[k] for k in sorted(active)],totals=dict(Counter(v['decision'] for v in active.values())))


def import_review(log,doc):
    if (doc.get('schema')!=1 or log.get('status')!='review only' or doc.get('match_id')!=log['match_id']
            or doc.get('control_key')!=log['control_key'] or not isinstance(doc.get('revisions'),dict)):
        raise ValueError('Different fixture or missing review history')
    # Never trust imported totals or names. Replay the history on this run.
    output=project(log,doc['revisions'])
    output['history']=doc['revisions']['history']
    return output


def main():
    from pathlib import Path
    from argparse import ArgumentParser
    parser=ArgumentParser(description='Rebuild a review-only player and team summary from a contact export.')
    parser.add_argument('evidence',type=Path)
    parser.add_argument('review',type=Path)
    args=parser.parse_args()
    if args.review.stat().st_size>6_000_000:raise ValueError('Review file too large')
    log,doc=(json.loads(p.read_text(encoding='utf-8-sig')) for p in (args.evidence,args.review))
    result=import_review(log,doc)
    payload=json.dumps(result,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
    name='reviewed-'+hashlib.sha256(payload).hexdigest()+'.json'
    path=args.evidence.with_name(name)
    if path.exists():
        if path.read_bytes()!=payload:raise ValueError('Existing snapshot is damaged')
    else:
        import os,tempfile
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        # Windows rename is no-replace and works on volumes without hard links.
        try:
            if os.name=='nt':os.rename(tmp,path)
            else:os.link(tmp,path)
        except FileExistsError:
            if path.read_bytes()!=payload:raise
        finally:tmp.unlink(missing_ok=True)
    print(path)


if __name__=='__main__':main()
