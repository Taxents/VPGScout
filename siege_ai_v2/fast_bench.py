"""Paired replay check for the optional fast camera pass. Measure teacher agreement separately."""
import sys,time
import cv2,numpy as np,torch
from scipy.optimize import linear_sum_assignment
from .baseline import LAB,save,digest
from .ball_data import frames,read
from .gpu_bench import guard
from .fast_players import detect,load,MODEL
from .camera_ball import candidates,load as load_ball
from .camera_stream import MODEL as BALL
from .camera_compare import evidence
from .pilot_compare import reviewed_changes
from .observations import controller_icons
from .stage3_tracker import DinoV2ReIDExtractor


def agreement(ref,actual,confidence=.5,tolerance=7):
    n=m=hits=0
    errors=[]
    for a,b in zip(ref,actual,strict=True):
        expected=np.array([p[:2] for p in a if p[3]>=confidence])
        seen=np.array([p[:2] for p in b])
        n+=len(expected)
        m+=len(seen)
        if not len(seen) or not len(expected):continue
        d=np.linalg.norm(expected[:,None]-seen[None,:],axis=2)
        u,v=linear_sum_assignment(np.where(d<=tolerance,d,1e5))
        matched=d[u,v]
        errors.extend(matched[matched<=tolerance].tolist())
        hits+=int(sum(matched<=tolerance))
    return dict(reference=n,detected=m,matched=hits,tolerance_px=tolerance,
                matched_fraction_reference=round(hits/max(1,n),4),
                matched_fraction_detections=round(hits/max(1,m),4),
                median_px=round(float(np.median(errors)),2) if errors else None)


def measure(worker_codec=False):
    from .ball_bench import stored
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<4*1024**3:raise RuntimeError('GPU busy')
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    spec=read('pilot.json')
    coverage=read('ball-coverage.json')
    teacher=read('camera-players.json')
    files=[f['sha256'] for f in spec['files']]
    if files!=coverage['files'] or files!=teacher['files']:raise ValueError('Different fixture')
    start=time.perf_counter()
    net=load()
    ball_net=load_ball(path=BALL)
    players,icons,periods=[],[],[]
    player_s=ball_s=features_s=0.
    for h,file in enumerate(spec['files'],1):
        inputs=[]
        n=file['frames']//5
        raw=[]
        for i,fr in frames(h,range(n)):
            inputs.append(cv2.resize(stored(fr),(960,540),interpolation=cv2.INTER_AREA)
                          if worker_codec else fr)
            if i%120==0:guard()
            if len(inputs)<8 and i+1<n:continue
            live=coverage['live'][len(players):len(players)+len(inputs)]
            packed=[a for a,ok in zip(inputs,live) if ok]
            t=time.perf_counter()
            people=detect(net,packed)
            player_s+=time.perf_counter()-t
            t=time.perf_counter()
            peaks=candidates(ball_net,packed)
            ball_s+=time.perf_counter()-t
            t=time.perf_counter()
            itr=iter(zip(people,peaks,packed,strict=True))
            for ok in live:
                if not ok:
                    players.append([])
                    icons.append([])
                    raw.append([])
                    continue
                boxes,points,img=next(itr)
                raw.append(points)
                icons.append(controller_icons(img))
                row=[]
                for x,y,height,q in boxes:
                    radius=max(4,round(height*.26))
                    patch=img[max(0,y-height):y,max(0,x-radius):x+radius]
                    desc=DinoV2ReIDExtractor._kit_lab6(patch)
                    row.append([x,y,height,q,*[int(a) for a in desc]])
                players.append(row)
            features_s+=time.perf_counter()-t
            inputs.clear()
            if len(players)%600==0:print(len(players),round(time.perf_counter()-start,1),flush=True)
        periods.append(raw)
    meta=dict(files=files,fps=6,match_id=spec['fixture']['match_id'],model=digest(BALL))
    output,_,_=evidence(dict(rows=players,files=files),dict(periods=periods,report=meta),dict(rows=icons,files=files))
    elapsed=time.perf_counter()-start
    report=dict(weights=digest(MODEL),worker_codec=worker_codec,ball_weights=digest(BALL),
        camera_seconds=elapsed,player_s=player_s,ball_s=ball_s,
        features_s=features_s,reserved_mib=torch.cuda.max_memory_reserved()//(1024**2),
        second_half_agreement=agreement(teacher['rows'][2880:],players[2880:]),
        comparison=reviewed_changes(read('review.json'),output['changes']),
        live=sum(coverage['live']),frames=len(players),observations=output['observations'],
        contact_samples=output['contact_samples'],device=torch.cuda.get_device_name())
    print(report)
    prefix='fast-stored' if worker_codec else 'fast'
    save(LAB/f'{prefix}-camera.json',report)
    save(LAB/f'{prefix}-control.json',output)

if __name__=='__main__':measure('--stored' in sys.argv)
