"""Local reviewer and revision-aware report generation. No production writes."""
from .baseline import LAB,ROOT,read,save
from .review_store import Store,encode
from .review_events import generate
import json,sys,math
from pathlib import Path
from urllib.parse import quote

def clock_at(anchors,t):
    left=[a for a in anchors if a[0]<=t]
    right=[a for a in anchors if a[0]>t]
    if not left or not right:return None
    a,b=left[-1],right[0]
    if b[0]-a[0]>10 or not 0<=(b[1]-a[1])/(b[0]-a[0])<=12:return None
    second=round(a[1]+(b[1]-a[1])*(t-a[0])/(b[0]-a[0]))
    return f"{second//60}:{second%60:02d}"

def apply_edits(store,run,events,roster,changes):
    # Check the whole batch before committing any change, including participant side.
    indexed={e["id"]:e for e in events}
    ids={p['uid']:p['side'] for p in roster}
    if changes['run']!=run or store.revision(run)!=changes['revision']:raise ValueError('stale or foreign revision')
    checked=[]
    for edit in changes['edits']:
        eid=edit['id']
        if eid not in indexed:raise ValueError('unknown or duplicate event')
        event=indexed.pop(eid)
        state=edit['state']
        if state not in ('pending','regain','second ball','rejected','unclear'):raise ValueError('unknown disposition')
        patch={k:edit.get(k) for k in ('winner','loser','state')}
        for field,role in [('winner','after'),('loser','before')]:
            uid=patch[field]
            if uid is not None and (state!='regain' or ids.get(uid)!=event[role]):
                raise ValueError('wrong side or unsupported credit')
        t=edit.get('corrected_s',event['s'])
        if not math.isfinite(t) or t<0 or abs(t-event['s'])>3:raise ValueError('out of window')
        patch['corrected_s']=t
        reason=edit['reason'].strip()
        if not 1<=len(reason)<=500:raise ValueError('reason required')
        checked.append((eid,encode(patch),reason))
    with store.write():
        rev=store.revision(run)
        if rev!=changes['revision']:raise ValueError('concurrent revision')
        for eid,value,reason in checked:
            rev+=1
            store.db.execute("INSERT INTO labels VALUES(?,?,?,?,?,unixepoch())",(run,eid,rev,value,reason))
        store.db.execute("UPDATE runs SET revision=? WHERE id=?",(rev,run))

def summarize(events,roster):
    metrics=[dict(won=[],lost=[],second=[]) for _ in range(2)]
    players={p['uid']:dict(p,won=[],lost=[]) for p in roster}
    for e in events:
        if e['state']=='second ball':
            metrics[e['after']]['second'].append(e['id'])
        if e['state']!='regain':continue
        for key,side,actor in [('won','after','winner'),('lost','before','loser')]:
            metrics[e[side]][key].append(e['id'])
            if e[actor] is not None:players[e[actor]][key].append(e['id'])
    assert len(metrics[0]['won'])==len(metrics[1]['lost']) and len(metrics[1]['won'])==len(metrics[0]['lost'])
    return metrics,list(players.values())

def build(manifest,run,edits=None):
    info=json.loads(manifest.read_text(encoding="utf8"))
    fixture=info['fixture']
    mid=fixture['match_id']
    store=Store()
    spec=json.loads(store.db.execute('select spec from runs where id=?',(run,)).fetchone()[0])
    if spec['match']!=mid or [p['sha256'] for p in spec['files']]!=[p['sha256'] for p in info['files']]:
        raise ValueError('unrelated source')
    if info.get('kit_order')!=[fixture['home_team'],fixture['away_team']]:
        raise ValueError('This pilot requires a verified white home and blue away kit mapping')
    roster=info['roster']
    if len({p['uid'] for p in roster if p['uid']>0})!=len(roster):
        raise ValueError('conflicting participant IDs')
    report=generate(store,run)
    if edits:apply_edits(store,run,report['events'],roster,edits)
    rev=store.revision(run)
    by_id={e['id']:e for e in report['events']}
    for row in store.db.execute('select * from labels where run=? and revision<=? order by revision',(run,rev)):
        by_id[row['event']].update(json.loads(row['patch']),reason=row['reason'])
    for e in report['events']:
        f=info['files'][e['period']-1]
        e['clock']=clock_at(f['anchors'],e.get('corrected_s',e['s']))
    report['teams'],report['players']=summarize(report['events'],roster)
    report.update(fixture=fixture,revision=rev,clubs=info['kit_order'],goals=info['changes'],
                  sources=[quote('../../'+f['path'].replace(chr(92),'/')) for f in info['files']],
                  offsets=[f['offset_s'] for f in info['files']],status='development only')
    store.publish(run,rev,report)
    store.close()
    save(LAB/'review.json',report)
    html=Path(__file__).with_name('review.html').read_text(encoding='utf8')
    from .tag_index import load_index
    from .pilot_compare import playback
    view = dict(report,tagIndex=load_index(run,roster),tracking=playback(report))
    camera_path=LAB/'camera-control.json'
    if camera_path.is_file():
        camera=json.loads(camera_path.read_text(encoding='utf8'))
        if (camera['match_id']==mid and camera['files']==[p['sha256'] for p in info['files']]
                and camera['status']=='review only' and camera['fps']==6 and
                len(camera['ball'])==len(camera['contacts'])==round(sum(f['duration'] for f in info['files'])*6)):
            view['camera']=camera
    (LAB/'review.html').write_text(html.replace('/*REPORT*/null',encode(view).replace('<',r'\u003c')),encoding='utf8')
    print(run,rev,report['teams'])

if __name__=='__main__':
    run=json.loads((LAB/'observation-6.json').read_text())['run']
    build(LAB/'pilot.json',run,json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')) if len(sys.argv)>1 else None)
