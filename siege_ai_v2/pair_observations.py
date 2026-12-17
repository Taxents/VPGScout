"""Streaming HUD telemetry for comparison with a second perspective."""
import subprocess
import cv2,numpy as np
from .hls_streamer import find_ffmpeg_exe
FPS=6
DURATION=32

def kernel(shape):
    y,x=np.mgrid[-6:7,-6:7]
    outside=(x*x+y*y>=23)&(x*x+y*y<=36)
    inside={'circle':x*x+y*y<=4,'triangle':(y>=-2)&(y<=2)&(np.abs(x)<=(y+3)*.52),
            'cross':((np.abs(x)<=1)&(np.abs(y)<=3))|((np.abs(y)<=1)&(np.abs(x)<=3))}[shape]
    return np.float32(inside/inside.sum()-outside/outside.sum())


KERNELS=[kernel(k) for k in ('circle','triangle','cross')]


def peaks(img):
    b,g,r=cv2.split(img.astype(np.float32))
    output=[]
    for src,k in zip((r-.55*g-.45*b,b-.5*g-.5*r,.55*r+.45*g-b),KERNELS):
        plane=cv2.filter2D(src,-1,k)
        yy,xx=np.where((plane>=7)&(plane==cv2.dilate(plane,np.ones((5,5),np.uint8))))
        points=sorted([(round(float(plane[y,x]),1),int(x),int(y)) for x,y in zip(xx,yy)
                       if 12<=x<=210 and 10<=y<=120],reverse=True)[:28]
        output.append(points)
    return output


def capture(url,t,heartbeat=None,*,crops=None):
    if heartbeat is None:
        from .gpu_bench import guard as heartbeat
    lead=min(4,int(t))
    filters=f'fps={FPS}:start_time=0,scale=1280:720,crop=224:128:528:566'
    if lead:filters+=f',trim=start_frame={lead*FPS},setpts=PTS-STARTPTS'
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
         '-ss',str(t-lead),'-t',str(DURATION+lead+1),'-threads','2','-i',url,'-an','-filter_threads','1',
         '-vf',filters,'-frames:v',str(FPS*DURATION),'-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    rows=[]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        try:
            while True:
                if len(rows)%36==0:heartbeat()
                buf=proc.stdout.read(224*128*3)
                if len(buf)!=224*128*3:break
                img=np.frombuffer(buf,np.uint8).reshape((128,224,3))
                if crops is not None:crops.append(img)
                rows.append(peaks(img))
            if proc.wait(timeout=15) or len(rows)!=FPS*DURATION:raise ValueError('Incomplete view')
        finally:
            if proc.poll() is None:proc.kill()
    return rows



