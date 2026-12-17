"""Temporary minimap crops for development, no retained broadcast files."""
import subprocess,sys
import cv2,numpy as np
from .baseline import LAB
from .hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe


def sample(start,duration,rate):
    url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
        '-ss',str(start),'-t',str(duration),'-threads','2','-i',url,'-an','-filter_threads','1',
        '-vf',f'fps={rate}:start_time=0:round=up,scale=1280:720,crop=224:128:528:566',
        '-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    n=224*128*3
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        try:
            with (LAB/'radar.tmp').open('wb') as out:
                i=0
                while True:
                    data=proc.stdout.read(n)
                    if len(data)!=n:break
                    out.write(data)
                    i+=1
                    if i%300==0:
                        out.flush()
                        print(i,flush=True)
            if proc.wait(timeout=15) or i<rate*duration*.98:raise RuntimeError('Replay decode incomplete')
            print(i,flush=True)
        finally:
            if proc.poll() is None:proc.kill()


def crops():
    path=LAB/'radar.tmp'
    return np.memmap(path,dtype='uint8',mode='r',shape=(path.stat().st_size//(128*224*3),128,224,3))


if __name__=='__main__':
    sample(*map(int,sys.argv[1:]))
