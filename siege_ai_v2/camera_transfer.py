"""Out-of-fixture smoke check on three short public openings. Transient crops only."""
import cv2,numpy as np,torch,sys
from .baseline import LAB,digest,save
from .fast_bench import agreement
from .fast_players import detect,load,MODEL
from .camera_stream import MODEL as BALL
from .camera_ball import load as load_ball,candidates
from .ball_path import select
from .check_openings import VOD,CASES
from .gpu_bench import guard
from .stage2_detectors import DFinePlayerDetector
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .coverage import inspect_broadcast


def check(debug=False):
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<5*1024**3:
        raise RuntimeError('GPU busy')
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    player=load()
    ball=load_ball(path=BALL)
    teacher=DFinePlayerDetector()
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    all_rows=[]
    for mid,base,clubs,tags in CASES:
        guard()
        start=base+16
        stream=stream_hls_slice_to_memory(url,start,20,target_fps=6,extract_audio=False)
        store=stream['frames']
        try:
            ing,coverage=inspect_broadcast(store,6,VOD,*clubs,tags)
            live=ing.live_frame_mask
            people,peaks,ref=[],[],[]
            for j in range(0,len(store),8):
                guard()
                mask=live[j:j+8]
                batch=[store[j+i] for i,ok in enumerate(mask) if ok]
                packed=iter(zip(detect(player,batch),candidates(ball,batch),teacher.detect_batch(batch),strict=True))
                for ok in mask:
                    if not ok:
                        peaks.append([])
                        continue
                    boxes,points,(targets,_)=next(packed)
                    people.append(boxes)
                    peaks.append(points)
                    ref.append([[round(b.foot_px[0]*.75),round(b.foot_px[1]*.75),round((b.y2-b.y1)*.75),b.conf]
                                for b in targets])
            path=select(peaks,6,live,ing.cut_frames)
            report=dict(mid=mid,start=start,tags=coverage['scoreboard'],frames=len(live),live=sum(live),
                agreement=agreement(ref,people),sightings=sum(p is not None for p in path))
            print(report,flush=True)
            all_rows.append(dict(report,ball=path))
            if debug:
                choices=np.flatnonzero([p is not None for p in path])
                patches=[]
                for i in choices[np.linspace(0,len(choices)-1,min(len(choices),12),dtype=int)]:
                    x,y,_=path[i]
                    image=cv2.resize(store[int(i)],(960,540),interpolation=cv2.INTER_AREA)
                    patch=cv2.copyMakeBorder(image,40,40,60,60,0)[y:y+80,x:x+120].copy()
                    cv2.putText(patch,str(i),(1,12),0,.38,(0,255,255),1)
                    patch[0:4,60]=patch[76:,60]=patch[40,0:4]=patch[40,116:]=(0,255,255)
                    patches.append(patch)
                while len(patches)<12:patches.append(np.zeros((80,120,3),np.uint8))
                sheet=np.vstack([np.hstack(patches[i:i+4]) for i in (0,4,8)])
                cv2.imwrite(str(LAB/f'camera-check-{mid}.png'),cv2.resize(sheet,None,fx=1.6,fy=1.6,interpolation=0))
        finally:
            store.close()
    save(LAB/'camera-transfer.json',dict(vod=VOD,player_model=digest(MODEL),ball_model=digest(BALL),
        scope='20 seconds per opening, candidate fixtures, teacher agreement only',openings=all_rows))

if __name__=='__main__':check('--debug' in sys.argv)
