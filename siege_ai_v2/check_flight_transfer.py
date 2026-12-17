"""Anonymous radar consistency test. No team attribution, reports or queue writes."""
import time,json
import cv2,torch
import numpy as np
from .check_red_layout import ROOT,VOD,START,guard,save,page,LAB
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .flight_radar import distance,proposals,path_checks,airborne
from .cross_view_motion import project_marks
from .batching import camera_batches,CameraInference
from .fast_players import StudentDetector
from .camera_stream import CameraStream,bodies
from .ball_path import select
from .stage3_tracker import DinoV2ReIDExtractor,UnsupervisedKitClassifier


def anonymous(store,d,*,markers=False):
    cam=CameraStream('cuda')
    detector=StudentDetector()
    infer=CameraInference(detector,8)
    kit=UnsupervisedKitClassifier()
    boxes,labs=[],[]
    for indices,batch in camera_batches(store,[True]*len(store),8,True):
        if indices.start%120==0:
            guard()
            if indices.start%600==0:print(indices.start,flush=True)
        mask=d['live'][indices.start:indices.stop]
        packed=[cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA)
                for frame,ok in zip(batch,mask,strict=True) if ok]
        cam.append(packed,mask)
        if cam.error:raise RuntimeError(cam.error)
        results=iter(zip(packed,infer.detect(packed),strict=True))
        for ok in mask:
            row=[]
            features=[]
            if ok:
                image,(row,_)=next(results)
                for b in row:
                    x,y=map(round,b.foot_px)
                    h=round(b.y2-b.y1)
                    radius=max(4,round(h*.26))
                    patch=image[max(0,y-h):y,max(0,x-radius):x+radius]
                    desc=DinoV2ReIDExtractor._kit_lab6(patch).astype(np.float32)
                    features.append(desc)
                    kit.observe(desc,x)
            if markers:cam.observe_bodies(image if ok else None,row)
            boxes.append(row)
            labs.append(features)
    detector.unload()
    cv2.setRNGSeed(1973)
    kit.fit()
    d['feet']=[bodies(p,c,kit,960,540) for p,c in zip(boxes,labs,strict=True)]
    d['body_marks']=[]
    if markers:
        for i,(marks,feet) in enumerate(zip(cam.body_marks,d['feet'],strict=True)):
            for x,y,h,k,q,u,v in marks:
                teams=[side for a,b,c,side in feet if (x,y,h)==(a,b,c)]
                if len(teams)==1:d['body_marks'].append([i,teams[0],k,q,x,y,h,u,v])
    d['ball']=select(cam.rows,6,d['live'],set(d['cuts']),supplemental=[])


def run(markers=False):
    guard()
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    data=page(LAB/'red-review.html')
    d=json.loads((ROOT/'decimal'/'detail.json').read_text())
    tr=data['tracking']
    assert not data['players'] and data['match_id']=='unverified'
    assert tr['start']==d['offset']==START and len(tr['frames'])==len(d['live'])==5400
    def progress(stage,pct,msg):
        guard()
        if pct!=getattr(progress,'last',None):print(stage,pct,flush=True)
        progress.last=pct
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    start=time.monotonic()
    stream=stream_hls_slice_to_memory(url,START,900,target_fps=6,extract_audio=False,
            progress_cb=progress,track_symbols=True,radar_pairs=True,interleaved=True)
    try:
        sym=stream['symbols']
        assert sym['red_applied']
        primary,temporal=sym['paired'],sym['interleaved']
        assert len(primary)==len(temporal)==10800
        anonymous(stream['frames'],d,markers=markers)
    finally:
        stream['frames'].close()
    rows=[v[v[:,3]>=180] if j%2 else v for j,v in enumerate(primary)]
    views=[]
    for side in (0,1):
        guard()
        view={}
        hidden=dict(tr,frames=[dict(ball=None) for f in tr['frames']],side=side,slots=[])
        project_marks(hidden,d,rows,ball_views=view)
        views.append({i:p for i,p in view.items() if d['ball'][i][2]>=.65})
    # Choose the kit cluster by geometric support only, before reading any ball labels.
    view=max(views,key=len)
    assert len(view)>2*min(map(len,views)),list(map(len,views))
    if markers:
        from .check_camera_curve import audit
        side=max(range(2),key=lambda j:len(views[j]))
        masked=dict(tr,frames=[dict(team=[]) for _ in tr['frames']],side=side)
        cam=project_marks(masked,d,rows)[0]
        guard()
        transfer=audit(data,d,set(),cam,temporal)
        print([{k:v for k,v in x.items() if k!='large'} for x in transfer],flush=True)
        save(ROOT/'curve-transfer.json',dict(vod=VOD,offset=START,fits=list(map(len,views)),results=transfer))
        return
    cuts=set(d['cuts'])|{i for i,v in enumerate(d['live']) if not v}
    q=path_checks(proposals(rows,temporal,view,cuts),view,cuts)
    raw={i:f['ball'] for i,f in enumerate(tr['frames']) if f['ball']}
    err={i:distance(raw[i],q[i][1]) for i in sorted(raw.keys()&q.keys())}
    result=dict(vod=VOD,offset=START,raw=len(raw),matched=len(err),fits=list(map(len,views)),
        errors=np.percentile(list(err.values()),[50,95,99]).round(3).tolist() if err else [],
        disagreements=[[i,round(e,2)] for i,e in err.items() if e>2.5],
        flight_samples=len(airborne(q,view,cuts)),wall_s=round(time.monotonic()-start,2),
        scope='Anonymous. Generic VPG tag. Same streamer as development match.')
    def context(group):
        close=isolated=0
        for i in group:
            close+=int(any(distance(raw[i],p)<2 for p in tr['frames'][i]['other']))
            isolated+=int(not any(j in raw and distance(raw[i],raw[j])<=7.5 for j in (i-1,i+1)))
        return dict(samples=len(group),near_opponent=close,isolated=isolated)
    result['all_readings']=context(raw)
    result['compared_readings']=context(err)
    result['large_disagreements']=context([i for i,e in err.items() if e>2.5])
    print(result,flush=True)
    save(ROOT/'flight-transfer.json',result)


if __name__=='__main__':
    import sys
    run('--markers' in sys.argv)
