"""Sample public replay windows for human transition checks. Keep labels separately."""
import json,subprocess
import cv2,numpy as np
from .baseline import LAB
from .ball_data import read
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe


def panels(extra=False,followup=False):
    guard()
    s=read('live-worker.json')
    if s['match_id']!=1658021 or s['source']!='2954983023':raise ValueError('Different source')
    data=json.loads((LAB/'live-worker'/s['run_id']/'camera-control.json').read_text())
    if data['offset']!=4970 or data['fps']!=6 or len(data['changes'])!=29:raise ValueError('Different timeline')
    url,_=resolve_twitch_hls_url(s['source'],prefer_height=720)
    groups=[]
    centers=[round(change['timestamp_s']*6) for change in data['changes']]
    if extra:
        centers=[483,487,549,821,835,870,1029,1034,1038,2260,3559,3562,3581,3850,5076,5087,5112]
    if followup:centers=[546,1178,3435,3886,4244,4813,4835]
    for n,center in enumerate(centers):
        if extra:n+=30
        if followup:n+=50
        start=center//6-2
        if not groups or start>groups[-1][1]+2:groups.append([start,start+5,[]])
        groups[-1][1]=start+5
        groups[-1][2].append((n,center))
    for a,b,items in groups:
        if all((LAB/f'actions-sample-{n}-2.png').exists() for n,c in items):continue
        guard()
        cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
            '-ss',str(4970+a),'-threads','2','-i',url,'-t',str(b-a),'-an','-filter_threads','1',
            '-vf','fps=12,scale=960:540','-pix_fmt','bgr24','-f','rawvideo','pipe:1']
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
            tiles={n:[] for n,c in items}
            for j in range(a*12,b*12):
                raw=proc.stdout.read(960*540*3)
                if len(raw)!=960*540*3:raise IOError('Short stream')
                image=np.frombuffer(raw,np.uint8).reshape((540,960,3))
                for n,c in items:
                    if not -18<=j-c*2<18:continue
                    i=round(j/2)
                    points=[p[:2] for p in data['ball'][i-1:i+2] if p]
                    if not points:
                        points=[p[:2] for p in data['ball'][i-4:i+5] if p]
                    if extra and c==487:points=[[400,195]]
                    x,y=map(round,np.median(points or [[480,270]],axis=0))
                    x,y=min(850,max(x,110)),min(498,max(y,92))
                    patch=image[y-92:y+42,x-110:x+110].copy()
                    cv2.putText(patch,str(j-2*c),(3,12),0,.38,(255,255,255),1,cv2.LINE_AA)
                    tiles[n].append(patch)
            proc.stdout.close()
            if proc.wait(timeout=25):raise IOError('Decoder failed')
        for n,values in tiles.items():
            if len(values)!=36:raise ValueError('Missing tiles')
            for phase in range(3):
                selected=values[phase::3]
                sheet=np.vstack([np.hstack(selected[:6]),np.hstack(selected[6:])])
                if not cv2.imwrite(str(LAB/f'actions-sample-{n}-{phase}.png'),sheet):raise OSError()
            print(n,flush=True)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--extra',action='store_true')
    modes.add_argument('--followup',action='store_true')
    args=parser.parse_args()
    panels(args.extra,args.followup)

