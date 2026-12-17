"""Streaming motion evidence for the offline solver. No video or URL is stored."""
import json, gzip, subprocess, time
from pathlib import Path
import cv2
import numpy as np


def motion(a,b):
    # Background flow, ignoring scoreboard, radar and streamer overlay.
    p=np.array([(x,y) for x in range(24,458,28) for y in range(53,214,21)
                if x<345 or y>110],np.float32)
    q,valid,e=cv2.calcOpticalFlowPyrLK(a,b,p,None,winSize=(17,17),maxLevel=2)
    ok=(valid.ravel()>0)&(e.ravel()<14)
    delta=float(cv2.mean(cv2.absdiff(a,b)[53:210,20:340])[0])
    if ok.sum()<10:return [0,0,0,round(delta,2)]
    shift=(q-p)[ok]
    centre=np.median(shift,axis=0)
    return [*np.round(centre.astype(float)*2,3).tolist(),
            int((np.linalg.norm(shift-centre,axis=1)<1.6).sum()),round(delta,2)]


def capture(d,path,heartbeat=lambda:None):
    from .source_alignment import seek
    from .hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe
    from .gpu_bench import guard
    from .pair_shapes import infer
    from .temporal_radar import TemporalRadar
    from .pixel_evidence import restore_hud
    from . import fast_players,temporal_ball
    from .second_camera import shirt
    from .field_registration import markings
    import torch
    guard()
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    net=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
    net.load_state_dict(torch.load(Path(__file__).with_name('models')/'pair-discs-v1.pt',
                                   weights_only=True,map_location='cpu'))
    people=fast_players.load()
    ball=temporal_ball.load('cuda')
    count=len(d['frames'])//6*30
    path=Path(path)
    path.mkdir(exist_ok=True,parents=True)
    spec=dict(vod=str(d['vod']),start=d['start'],hz=30,count=count,version=1)
    meta=path/'source.json'
    if meta.exists() and json.loads(meta.read_bytes())!=spec:raise ValueError('Different source')
    meta.write_text(json.dumps(spec))
    url,height=resolve_twitch_hls_url(spec['vod'],prefer_height=720)
    print('Input',spec,height,flush=True)
    started=time.monotonic()
    for lo in range(0,count,1800):
        dest=path/f'{lo:06d}.json.gz'
        if dest.exists():continue
        hi=min(count,lo+1800)
        first=max(0,lo-30)
        end=min(count,hi+30)
        begin,filters=seek(d['start']+first/30,30)
        cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','25000000',
             '-ss',str(begin),'-threads','3','-i',url,'-an','-filter_threads','2',
             '-vf',filters+',scale=1280:720','-frames:v',str(end-first),
             '-pix_fmt','bgr24','-f','rawvideo','pipe:1']
        rows=[]
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            try:
                buf={}
                def read(t):
                    raw=proc.stdout.read(1280*720*3)
                    if len(raw)!=1280*720*3:raise IOError(f'Video ended at {t}')
                    im=np.frombuffer(raw,np.uint8).reshape(720,1280,3)
                    buf[t]=(im,cv2.cvtColor(cv2.resize(im,(480,270)),cv2.COLOR_BGR2GRAY),restore_hud(im))
                cursor=first
                for a in range(lo,hi,12):
                    if (a-lo)%180==0:guard();heartbeat()
                    b=min(a+12,hi)
                    while cursor<min(end,b+3):read(cursor);cursor+=1
                    def frame(i):return buf[min(end-1,max(first,i))]
                    peaks=temporal_ball.peaks(ball,[temporal_ball.features(frame(i-3)[0],frame(i)[0],frame(i+3)[0]) for i in range(a,b)])
                    radar=infer(net,[frame(i)[2] for i in range(a-1,b+1)],heartbeat)[1:-1]
                    bodies=iter(fast_players.detect(people,[frame(i)[0] for i in range(a,b) if i%2==0],.28))
                    for i in range(a,b):
                        im,gray,_=frame(i)
                        players=lines=None
                        if i%2==0:players=[p+shirt(im,p) for p in next(bodies)]
                        if i%5==2:
                            mask=markings(im)
                            segments=cv2.HoughLinesP(mask,1,np.pi/180,40,minLineLength=65,maxLineGap=8)
                            lines=[] if segments is None else segments.reshape(-1,4)[:24].tolist()
                        rows.append([motion(frame(i-1)[1],gray),peaks[i-a],
                                     [p[:5].tolist() for p in radar[i-a] if max(p[2:5])>=130],players,lines])
                    buf={t:v for t,v in buf.items() if t>=b-3}
                while cursor<end:read(cursor);cursor+=1
            finally:
                proc.stdout.close()
                if proc.poll() is None and len(rows)!=hi-lo:proc.kill()
            if proc.wait() or len(rows)!=hi-lo:raise IOError('Incomplete decode')
        tmp=dest.with_suffix('.partial')
        tmp.write_bytes(gzip.compress(json.dumps(rows,separators=(',',':')).encode(),compresslevel=2))
        tmp.replace(dest)
        print(spec['vod'],hi,'/',count,round(time.monotonic()-started,1),flush=True)


def load(d,path):
    path=Path(path)
    meta=json.loads((path/'source.json').read_bytes())
    count=len(d['frames'])//6*30
    if meta!=dict(vod=str(d['vod']),start=d['start'],hz=30,count=count,version=1):
        raise ValueError('Unbound input')
    rows=[]
    for lo in range(0,count,1800):
        block=json.loads(gzip.decompress((path/f'{lo:06d}.json.gz').read_bytes()))
        if len(block)!=min(1800,count-lo):raise ValueError('Missing samples')
        rows.extend(block)
    return rows


if __name__=='__main__':
    import sys
    for name in sys.argv[3:]:
        capture(json.loads((Path(sys.argv[1])/name/'timeline.json').read_bytes()),Path(sys.argv[2])/name)
