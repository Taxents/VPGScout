"""Reproduce the installed 720p Siege replay. Retain numeric marker candidates only."""
from .baseline import LAB,save
from .gpu_bench import guard
from .classic_radar import load,detect,WEIGHTS
from .baseline import digest
import subprocess, numpy as np, cv2
from siege_ai_v2.hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe
def capture(start,duration):
 url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
 cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
        '-ss',str(start),'-t',str(duration),'-threads','2','-i',url,'-an','-filter_threads','1',
        '-vf','fps=6,scale=1280:720,crop=224:128:528:566',
        '-pix_fmt','bgr24','-f','rawvideo','pipe:1']
 with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
  try:
   rows=[];batch=[];model=load("cuda")
   while True:
    if not batch:guard()
    buf=proc.stdout.read(224*128*3)
    if len(buf)!=224*128*3:break
    batch.append(np.frombuffer(buf,np.uint8).reshape((128,224,3)))
    if len(batch)==24:
     rows.extend(detect(model,batch))
     batch.clear()
   if proc.wait(timeout=15) or not rows:raise RuntimeError('No radar samples')
   if batch:rows.extend(detect(model,batch))
   return rows
  finally:
   if proc.poll() is None:proc.kill()

if __name__=='__main__':
    guard()
    rows=capture(4970,900)
    assert len(rows)==5400
    save(LAB/'radar-recovery.json',dict(match_id=1658021,start=4970,vod='2954983023',fps=6,weights=digest(WEIGHTS),rows=rows))
    print(len(rows))
