"""Audit numeric score readings on the public VPG scoreboard without retaining video."""
from .gpu_bench import guard
from .coverage import board_position,score_digits,score_changes
from .baseline import LAB,save
from rapidocr_onnxruntime import RapidOCR
from collections import Counter
import subprocess, numpy as np, cv2
from siege_ai_v2.hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe
def capture(start,duration):
 url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
 cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
        '-ss',str(start),'-t',str(duration),'-threads','2','-i',url,'-an','-filter_threads','1',
        '-vf','fps=1/3,scale=1280:720,crop=256:120:0:0',
        '-pix_fmt','bgr24','-f','rawvideo','pipe:1']
 with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
  try:
   rows=[]
   while True:
    if len(rows)%20==0:guard()
    buf=proc.stdout.read(256*120*3)
    if len(buf)!=256*120*3:break
    rows.append(np.frombuffer(buf,np.uint8).reshape((120,256,3)))
   if proc.wait(timeout=15) or not rows:raise RuntimeError('No radar samples')
   return rows
  finally:
   if proc.poll() is None:proc.kill()

def run():
 guard()
 ocr=RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1,use_angle_cls=False)
 readings=[]
 image=np.zeros((720,1280,3),np.uint8)
 for i,crop in enumerate(capture(3776,900)):
  if i%50==0:guard()
  image[:120,:256]=crop
  board=board_position(image)
  if board is None:continue
  score=score_digits(board,ocr)
  reg,x,y=board
  values,_=ocr.text_recognizer([reg[y-37:y-18,x+66:x+94],reg[y-18:y,x+66:x+94]])
  readings.append([3776+3*i+1.5,score,[[v,round(float(q),3)] for v,q in values]])
 save(LAB/'transfer-discs/score-readings.json',readings)
 print(Counter(str(s) for t,s,v in readings),score_changes([(t,s) for t,s,v in readings if s is not None]))
if __name__=='__main__':run()
