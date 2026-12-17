"""Sample a public VPG-linked archive without retaining a video."""
import sys,subprocess
import cv2,numpy as np
from .baseline import LAB
from .hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe


def stream(vod,start,duration,rate,width=1280):
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    height=width*9//16
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
        '-ss',str(start),'-t',str(duration),'-threads','2','-i',url,'-an','-filter_threads','1',
        '-vf',f'fps={rate}:start_time=0:round=up,scale={width}:{height}',
        '-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    n=width*height*3
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        try:
            while True:
                data=proc.stdout.read(n)
                if len(data)!=n:break
                yield np.frombuffer(data,np.uint8).reshape(height,width,3)
            if proc.wait(timeout=15):raise RuntimeError('Replay decode failed')
        finally:
            if proc.poll() is None:proc.kill()


if __name__=='__main__':
    vod,start,duration,step,width=map(int,sys.argv[1:])
    images=[]
    for i,f in enumerate(stream(str(vod),start,duration,1/step,width)):
        f=f.copy()
        cv2.putText(f,str(start+i*step),(8,23),0,.6,(10,255,255),2)
        images.append(f)
    if not images:raise RuntimeError('No samples')
    cols=min(4 if width<=400 else 1,len(images))
    while len(images)%cols:images.append(np.zeros_like(images[0]))
    cv2.imwrite(str(LAB/'probe.png'),np.vstack([np.hstack(images[i:i+cols]) for i in range(0,len(images),cols)]))
