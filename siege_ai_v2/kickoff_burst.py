"""Short native radar re-read when a kickoff is visible but colours are briefly covered."""
import subprocess
import numpy as np
from .hls_streamer import find_ffmpeg_exe

FPS=30
SECONDS=6


def images(url,second):
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','10000000',
         '-ss',str(second),'-t',str(SECONDS),'-i',url,'-map','0:v:0','-an',
         '-vf',f'fps={FPS},scale=1280:720,crop=224:128:528:566',
         '-frames:v',str(FPS*SECONDS),'-f','rawvideo','-pix_fmt','bgr24','pipe:1']
    p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=23)
    if p.returncode or len(p.stdout)!=FPS*SECONDS*128*224*3:
        raise ValueError('Incomplete opening')
    return np.frombuffer(p.stdout,np.uint8).reshape(-1,128,224,3)


def scan(url,second,layout):
    from . import classic_radar as radar,triangle_radar as alt
    from .baseline import digest
    device='cuda' if radar.torch.cuda.is_available() else 'cpu'
    weights=alt.MODEL if layout=='triangles' else radar.WEIGHTS
    frames=images(url,second)
    model=radar.load(device,weights)
    rows=[]
    for i in range(0,len(frames),24):
        rows.extend(radar.detect(model,frames[i:i+24]))
    if layout=='triangles':rows=list(map(alt.clean,rows))
    return dict(model=digest(weights),rows=rows,start=second,fps=FPS,layout=layout)
