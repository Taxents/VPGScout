"""Lightweight, CPU-only broadcast checks. Times are absolute replay seconds."""
import cv2, numpy as np, subprocess, time, sys, os, re
from .baseline import LAB,read,save,now
from .coverage import board_position, read_board, score_digits, assess,score_changes
from .hls_streamer import find_ffmpeg_exe,resolve_twitch_hls_url,is_fc27_running

def split(anchors):
    """Split only sustained clock resets. Keep isolated OCR mistakes for inspection."""
    start=0
    for i in range(3,len(anchors)-2):
        before=[x[1] for x in anchors[i-3:i]]
        after=[x[1] for x in anchors[i:i+3]]
        if min(before)-max(after)>1200 and min(before)>2400 and max(after)<1200:
            yield anchors[start:i]
            start=i
    if anchors[start:]:yield anchors[start:]

def evaluate(anchors,fixture,abbr=('', ''),step=4):
    results=[]
    for group in split(anchors):
        dur=sum(min(step,max(0,b[0]-a[0])) for a,b in zip(group,group[1:]))
        cov=assess([a[:4] for a in group],fixture['home_team'],fixture['away_team'],dur,abbr)
        changes,final=score_changes([(a[0],tuple(a[4])) for a in group if a[4] is not None])
        expected=f"{fixture['home_score']}-{fixture['away_score']}"
        reasons=[k for k,ok in [('clock',cov['clock_complete']),('teams',cov['teams_match']),
                                  ('score',expected==final)] if not ok]
        results.append(dict(start=group[0][0],end=group[-1][0],score=final,changes=changes,
                            tags=cov['scoreboard'],bins=cov['clock_bins'],missing=reasons))
    return results

def probe(vod,offset,seconds,mid,step=4):
    if is_fc27_running():raise InterruptedError("Paused for game")
    from rapidocr_onnxruntime import RapidOCR
    assert re.fullmatch('[0-9]+',vod) and offset>=0 and 1<=seconds<=5400
    cv2.setNumThreads(1)
    ocr=RapidOCR(intra_op_num_threads=1,inter_op_num_threads=1,use_angle_cls=False)
    c=read()
    fixture=dict(c.execute("select * from fixtures where match_id=?",(mid,)).fetchone())
    abbr=tuple((c.execute('select team_abbr from clubs where team_name=?',(fixture[k],)).fetchone() or [''])[0] or ''
                for k in ('home_team','away_team'))
    c.close()
    start=time.monotonic()
    url,height=resolve_twitch_hls_url(vod,prefer_height=720)
    anchors,i=scan(url,offset,seconds,step,ocr)
    windows=evaluate(anchors,fixture,abbr,step)
    info=dict(vod=vod,offset=offset,mid=mid,frames=i,height=height,step=step,utc=now(),
              elapsed_s=round(time.monotonic()-start,2),anchors=anchors,windows=windows)
    LAB.mkdir(exist_ok=True)
    save(LAB/f'archive-{vod}-{offset}.json',info)
    print(i,len(anchors),windows,info['elapsed_s'])


def scan(url,offset,seconds,step,ocr,heartbeat=None):
    # Discard everything except a small scoreboard region, with no media file on disk.
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
         '-ss',str(offset),'-t',str(seconds),'-threads','1','-i',url,'-an','-filter_threads','1',
         '-vf',f'fps=1/{step}:start_time=0:round=up,scale=1280:720,crop=256:120:0:0',
         '-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    anchors=[]
    img=np.zeros((720,1280,3),np.uint8)
    i=0
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        try:
            while True:
                buf=proc.stdout.read(256*120*3)
                if len(buf)!=256*120*3:break
                img[:120,:256]=np.frombuffer(buf,np.uint8).reshape((120,256,3))
                board=board_position(img)
                r=read_board(board,ocr)
                if r:anchors.append([offset+i*step,*r,score_digits(board,ocr)])
                i+=1
                if i%5==0 and is_fc27_running():raise InterruptedError("Paused for game")
                if i%5==0 and heartbeat:heartbeat()
            if proc.wait(timeout=15) or not i:raise RuntimeError('Source decode failed')
        finally:
            if proc.poll() is None:proc.kill()
    return anchors,i

if __name__=='__main__':
    probe(sys.argv[1],*map(int,sys.argv[2:]))
