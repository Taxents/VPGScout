"""Paired ball and body benchmark on a local development match. No queue or media writes."""
import json, math
from .baseline import LAB,digest
from .ball_data import read
from .camera_ball import WEIGHTS
from .camera_control import analyze
from .control_ledger import build
from .lineup_report import save_evidence
from .pilot_compare import reviewed_changes

TRIAL=WEIGHTS.with_name('camera-ball-v3.pt')
PATH=LAB/'contact-trial'


def collect():
    from . import camera_stream, camera_screen
    from unittest.mock import patch
    original=camera_stream.analyze
    def capture(rows,players,icons,fps,live,cuts,offset):
        payload=dict(rows=rows,players=players,icons=icons,fps=fps,live=[bool(v) for v in live],
            cuts=sorted(map(int,cuts)),offset=offset,model=digest(TRIAL))
        save_evidence(PATH/'observations.json',payload)
        return original(rows,players,icons,fps,live,cuts,offset)
    camera_screen.guard()
    camera_screen.torch.set_num_threads(3)
    camera_screen.cv2.setNumThreads(2)
    spec=read('pilot.json')
    if spec['fixture']['match_id']!=1653934:raise ValueError('Different source')
    store=camera_screen.FrameStore()
    try:
        stream=camera_screen.decode_halves(store)
        PATH.mkdir(exist_ok=True)
        with patch.object(camera_stream,'MODEL',TRIAL),patch.object(camera_stream,'RECHECK',False),patch.object(camera_stream,'analyze',capture):
            info=camera_screen.screen(store,stream['period_starts'],6,1653934,spec['kit_order'],('ACG','DP'),
                '2-1',spec['roster'],'auto',PATH)
        save_evidence(PATH/'screen.json',info)
        print(info['screen_s'],info['camera'])
    finally:store.close()


def load():
    raw=read('contact-trial/observations.json')
    if raw.pop('model')!=digest(TRIAL):raise ValueError('Stale trial')
    trial=raw.pop('rows')
    benchmark=read('ball-detections.json')
    if benchmark['report']['files']!=read('ball-checks.json')['files']:raise ValueError('Source mismatch')
    prev=sum(benchmark['periods'],[])
    return raw,prev,trial


def verify_crops():
    from .ball_bench import stored,frames,guard,cv2,torch,load as model
    from .camera_ball import candidates
    import time
    guard()
    if torch.cuda.mem_get_info()[0]<4*1024**3:raise RuntimeError('GPU busy')
    primary=model(path=WEIGHTS.with_name('camera-ball-v2.pt'))
    check=model(path=TRIAL)
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    raw,baseline,_=load()
    rows=[]
    speed=[0.,0.]
    for p,half in enumerate(read('ball-detections.json')['periods'],1):
        packed=[]
        for i,fr in frames(p,range(len(half))):
            if i%120==0:guard()
            packed.append(cv2.resize(stored(fr),(960,540),interpolation=cv2.INTER_AREA))
            if len(packed)==8 or i+1==len(half):
                for k in (0,1):
                    start=time.perf_counter()
                    result=candidates(primary,packed,check if k else None,bool(k))
                    speed[k]+=time.perf_counter()-start
                    if k:rows.extend(result)
                packed.clear()
            if i%900==0:print(p,i,speed,flush=True)
    if len(rows)!=len(baseline):raise ValueError('Different samples')
    save_evidence(PATH/'verified-rows.json',dict(rows=rows,time_s=speed,model=digest(TRIAL)))


def compare():
    raw,baseline,trial=load()
    points=read('ball-checks.json')['points']
    offset=read('ball-detections.json')['periods'][0]
    checks=[(i+p*len(offset),x,y) for p,half in enumerate(points) for i,x,y in half]
    additional=read('contact-checks.json')
    if additional['period']!=2 or additional['sha256']!=read('pilot.json')['files'][1]['sha256']:
        raise ValueError('Different validation footage')
    other=[(i+len(offset),x,y) for i,x,y in additional['points']]
    scores={}
    versions=[('baseline',baseline),('trial',trial)]
    if (PATH/'verified-rows.json').exists():
        fused=read('contact-trial/verified-rows.json')
        if fused['model']!=digest(TRIAL):raise ValueError('Stale verifier')
        versions.append(('verified',fused['rows']))
        paired=[]
        for row,boosted in zip(baseline,fused['rows'],strict=True):
            original={(x,y):q for x,y,q in row}
            paired.append([[x,y,original[x,y],q] for x,y,q in boosted])
        versions.append(('guarded',paired))
    for version,peaks in versions:
        detail=analyze(peaks,**raw)
        detail.update(match_id=1653934,model=version)
        camera=dict(model=version,events=detail['changes'],kit_basis='scoreboard')
        ledger=build(dict(match_id=1653934,vod=None,camera=camera),detail)
        def score(path,labels=checks):
            errors=[math.dist((x,y),path[i][:2]) for i,x,y in labels if path[i]]
            return [sum(e<=4 for e in errors),sum(e>4 for e in errors),len(labels)-len(errors)]
        selected=[detail['changes'][e['event']] for e in ledger['events'] if not e['reason']]
        contested=[detail['changes'][e['event']] for e in ledger['events'] if e.get('occluded_exchange')]
        report=dict(raw=score([p[0] if p else None for p in peaks]),filtered=score(detail['ball']),
            other_raw=score([p[0] if p else None for p in peaks],other),other_filtered=score(detail['ball'],other),
            ball=detail['observations'],contacts=detail['contact_samples'],spans=len(ledger['spans']),
            hits=reviewed_changes(read('review.json'),detail['changes']),
            contested=reviewed_changes(read('review.json'),contested),
            supported=reviewed_changes(read('review.json'),selected))
        scores[version]=report
        print(version,report['raw'],report['filtered'],report['other_raw'],report['other_filtered'],
              report['ball'],report['contacts'],report['spans'],
              [(report[k]['predictions'],report[k]['matched']) for k in ('hits','supported','contested')])
        save_evidence(PATH/(version+'.json'),detail)
    save_evidence(PATH/'comparison.json',scores)


if __name__=='__main__':
    import sys
    if '--collect' in sys.argv:collect()
    if '--crops' in sys.argv:verify_crops()
    compare()

