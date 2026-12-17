"""Versioned camera review queue. Never repurpose the existing marker-only revision."""
from pathlib import Path
import json,sys
from .baseline import LAB,digest,save
from .review_store import Store,encode
from .review_report import apply_edits,clock_at,summarize


def merge_events(original,changes,files):
    events=[dict(e) for e in original]
    used=set()
    for c in changes:
        t=c['timestamp_s']
        periods=[i for i,f in enumerate(files) if f['offset_s']<=t<f['offset_s']+f['duration']]
        if len(periods)!=1 or c['team'] not in ('HOME','AWAY'):
            raise ValueError('Camera event outside the reviewed source')
        k=periods[0]
        if c['previous_s']<files[k]['offset_s'] or c['previous_s']>t:
            raise ValueError('Camera change crosses period')
        local=round(t-files[k]['offset_s'],3)
        after=int(c['team']=='AWAY')
        hits=[(abs(e.get('corrected_s',e['s'])-local),i) for i,e in enumerate(original)
            if i not in used and e['period']==k+1 and e['after']==after and abs(e.get('corrected_s',e['s'])-local)<=1]
        if hits:
            _,i=min(hits)
            used.add(i)
            events[i]['camera']=c
        else:
            events.append(dict(id=f'C{k+1}-{round(local*1000)}',s=local,period=k+1,after=after,before=1-after,
                state='pending',winner=None,loser=None,method='camera',contacts=c['contacts'],
                clock=clock_at(files[k]['anchors'],local),camera=c))
    if len({e['id'] for e in events})!=len(events):raise ValueError('Duplicate camera event')
    return sorted(events,key=lambda e:(e['period'],e['s']))


def build(edits=None):
    def load(file):
        return json.loads((LAB/file).read_text(encoding='utf8'))
    manifest=load('pilot.json')
    ref=load('review.json')
    camera=load('camera-control.json')
    mid=ref['fixture']['match_id']
    files=manifest['files']
    fps=camera['fps']
    if (camera['match_id']!=mid or mid!=manifest['fixture']['match_id'] or camera['status']!='review only'
            or camera['files']!=[f['sha256'] for f in files] or camera['offset']!=0 or
            len(camera['ball'])!=len(camera['contacts']) or len(camera['ball'])!=sum(round(fps*f['duration']) for f in files)):
        raise ValueError('Camera replay source mismatch')
    config=dict(base=ref['run'],revision=ref['revision'],evidence=digest(LAB/'camera-control.json'),
                parent=digest(LAB/'review.json'),method='camera-review-1')
    roster=manifest['roster']
    events=merge_events(ref['events'],camera['changes'],files)
    store=Store()
    try:
        run=store.register(mid,files,config)
        while job:=store.claim(run):
            offset=files[job['period']-1]['offset_s']
            samples=[]
            for j in range(round(job['start']*fps),round(job['stop']*fps)):
                idx=round(offset*fps)+j
                samples.append(dict(s=j/fps,ball=camera['ball'][idx],team=camera['contacts'][idx]))
            store.finish(job,samples,0)
        if edits is not None:apply_edits(store,run,events,roster,edits)
        revision=store.revision(run)
        index={e['id']:e for e in events}
        for change in store.db.execute('SELECT * FROM labels WHERE run=? AND revision<=? ORDER BY revision',(run,revision)):
            e=index[change['event']]
            e.update(json.loads(change['patch']),reason=change['reason'])
            e['clock']=clock_at(files[e['period']-1]['anchors'],e['corrected_s'])
        teams,players=summarize(events,roster)
        report=dict(ref,run=run,events=events,teams=teams,players=players,revision=revision,parent=config)
        store.publish(run,revision,report)
        save(LAB/'camera-review.json',report)
    finally:
        store.close()
    from .tag_index import load_index
    from .pilot_compare import playback
    view=dict(report,tracking=playback(ref),tagIndex=load_index(ref['run'],roster),camera=camera)
    if (LAB/'pass-audit.json').exists():
        passes=load('pass-audit.json')
        if passes.get('match_id')==mid and passes.get('files')==camera['files']:
            view['passAudit']=passes['gpu-student']['review']
    if (LAB/'camera-screening.json').exists():
        audit=load('camera-screening.json')
        if audit['artifact']==config['evidence']:
            view['screening']=audit['items']
    html=Path(__file__).with_name('review.html').read_text(encoding='utf8')
    body=html.replace('/*REPORT*/null',encode(view).replace('<',r'\u003c'))
    path=LAB/'camera-review.html'
    tmp=path.with_suffix('.partial')
    tmp.write_text(body,encoding='utf8')
    tmp.replace(path)
    print(run,revision,len(events),'sequences',sum(e['state']=='pending' for e in events),'pending')


if __name__=='__main__':
    build(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')) if len(sys.argv)>1 else None)
