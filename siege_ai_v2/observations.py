"""CPU pilot for reviewing two contrasting kit colors. No name or club inference.
The two streams are measured independently in their own coordinate spaces."""
import time,os,json,math,sys
import cv2,numpy as np
from .baseline import ROOT, LAB, digest, save
from .coverage import board_position
from .review_store import Store

def objects(mask):
    return cv2.connectedComponentsWithStats(mask,connectivity=8)[2][1:]

def radar(frame):
    # Classic perspective HUD at 960 x 540. Never stretch faded dots into a formation.
    cut=frame[432:513,385:575]
    if cv2.mean(cut)[1]>105:return None
    h=cv2.cvtColor(cut,cv2.COLOR_BGR2HSV)
    red=cv2.bitwise_or(cv2.inRange(h,(0,95,85),(11,255,255)),cv2.inRange(h,(169,95,85),(180,255,255)))
    yellow=cv2.inRange(h,(18,120,165),(36,255,255))
    def pts(mask):
        result=[]
        for x,y,w,b,a in objects(mask).tolist():
            if not (2<=w<=9 and 2<=b<=9 and 4<=a<=55):continue
            u,v=x+w/2,y+b/2
            # The panel narrows at the top. Only normalized locations are supported.
            width=144+v*.54
            nx=(u-95)/width+.5
            if 0<=nx<=1:result.append([round(nx,4),round(v/81,4)])
        return result
    y=pts(yellow)
    return dict(circles=pts(red),ball_candidate=y[0] if len(y)==1 else None)

def ball_spots(roi):
    # Tiny bright neutral dots on turf. Player markers have a dark outline.
    gray=cv2.cvtColor(roi,cv2.COLOR_BGR2GRAY)
    high=cv2.threshold(gray,168,255,cv2.THRESH_BINARY)[1]
    high[:81,720:]=0
    high[:22,:160]=0
    high[375:,380:580]=0
    candidates=[]
    for x,y,w,h,area in objects(high).tolist():
        if not (2<=w<=7 and 2<=h<=7 and 4<=area<=31 and min(w,h)>=max(w,h)*.60):continue
        x+=w//2
        y+=h//2
        if x<12 or x>944 or y<8 or y>406:continue
        window=gray[y-5:y+6,x-5:x+6]
        center=window[3:8,3:8]
        surround=window.copy()
        surround[3:8,3:8]=int(window[0,0])
        mean,std=cv2.meanStdDev(surround)
        contrast=float(cv2.minMaxLoc(center)[1]-mean[0,0])
        st=float(std[0,0])
        if st>23 or contrast<55 or not 65<=mean[0,0]<=170:continue
        if cv2.countNonZero(cv2.inRange(window,0,int(mean[0,0])-25))>6:continue
        score=round(contrast*.17-st-abs(area-11)*.4,2)
        candidates.append([x,y+55,area,score])
    return sorted(candidates,key=lambda b:-b[3])[:6]

def controller_icons(frame):
    # Screen/gamepad label: hollow upper outline, filled lower controller, then a short name.
    # This is evidence for the selected avatar, not proof of ball ownership.
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    binary=cv2.threshold(gray,175,255,0)[1]
    out=[]
    for x,y,w,h,a in objects(binary).tolist():
        if not (13<=w<=19 and 11<=h<=16 and 70<a<205 and 36<y<410 and 12<x<877):continue
        if (x<180 and y<76) or (x>715 and y<136):continue
        icon=binary[y:y+h,x:x+w]
        if cv2.mean(icon[:2])[0]<95 or cv2.mean(icon[3:6,3:-3])[0]>105:continue
        if min(cv2.mean(icon[:8,:2])[0],cv2.mean(icon[:8,-2:])[0])<75:continue
        letters=binary[y+3:y+12,x+w:x+w+63]
        columns=np.nonzero(np.any(letters,axis=0))[0]
        if len(columns)<9 or columns[0]>7:continue
        gaps=np.flatnonzero(np.diff(columns)>6)
        end=columns[gaps[0]] if len(gaps) else columns[-1]
        cx=int(x+(w+int(end)+1)/2)
        if end<9:continue
        out.append([cx,y])
    return out


def controllers(frame):
    out=[]
    for cx,y in controller_icons(frame):
        # Local blue/white kit evidence between marker and feet, restricted to this kit profile.
        rgb=frame[y+26:y+53,cx-7:cx+8]
        hsv=cv2.cvtColor(rgb,cv2.COLOR_BGR2HSV)
        blue=cv2.countNonZero(cv2.inRange(hsv,(97,85,80),(131,255,255)))
        white=cv2.countNonZero(cv2.inRange(hsv,(0,0,168),(180,68,255)))
        if max(blue,white)>=25 and abs(blue-white)>max(blue,white)*.3:
            out.append([cx,y+50,int(blue>white),blue,white])
    return out

def observe(frame,t):
    f=cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA)
    row={'s':round(t,4),'live':False}
    if board_position(f) is None:return row
    roi=f[55:470]
    hsv=cv2.cvtColor(roi,cv2.COLOR_BGR2HSV)
    turf=cv2.inRange(hsv,(25,50,45),(92,255,255))
    if cv2.countNonZero(turf)<.52*turf.size:return row
    row.update(live=True,radar=radar(f),markers=controllers(f))
    white=cv2.inRange(hsv,(0,0,168),(180,68,255))
    blue=cv2.inRange(hsv,(97,85,80),(131,255,255))
    players=[]
    balls=ball_spots(roi)
    for kit,mask in enumerate([white,blue]):
        mask[:81,720:]=0
        mask[:22,:160]=0
        mask[375:,380:580]=0
        # A long white line or HUD text is not a jersey. Require a local grass surround.
        for x,y,w,h,area in objects(mask).tolist():
            if x<12 or x+w>=948 or y<8 or y+h>=409:continue
            cx=x+w//2
            if not (4<=w<=23 and 6<=h<=30 and (52 if kit==0 else 34)<=area<=300 and h>=w*.65 and area>=.28*w*h):continue
            if cv2.mean(turf[y-6:y+h+12,x-8:x+w+8])[0]<104:continue
            players.append([cx,round(y+h+55+7+y*.009),kit,area])
    unique=[]
    for p in sorted(players,key=lambda p:-p[3]):
        if not any(abs(q[0]-p[0])<10 and abs(q[1]-p[1])<18 for q in unique):
            unique.append(p)
    row.update(players=unique,balls=balls)
    return row

def low_priority():
    cv2.setNumThreads(1)
    if os.name=='nt':
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)

def extract(store,job,f,rate):
    start=time.monotonic()
    path=ROOT/f['path']
    cap=cv2.VideoCapture(str(path),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,2])
    if not cap.isOpened():raise OSError('decoder unavailable')
    rows=[]
    try:
        fps=cap.get(5)
        first=math.ceil(job['start']*fps)
        stop=min(int(cap.get(7)),math.ceil(job['stop']*fps))
        cap.set(1,first)
        last=start
        for i in range(first,stop):
            if not cap.grab():raise OSError('truncated source')
            if i%max(1,round(fps/rate)):continue
            ok,frame=cap.retrieve()
            if not ok:raise OSError('bad frame')
            rows.append(observe(frame,i/fps))
            if time.monotonic()-last>15:
                store.heartbeat(job)
                last=time.monotonic()
    finally:cap.release()
    store.finish(job,rows,time.monotonic()-start)

def worker(manifest,rate=6,limit=None):
    low_priority()
    info=json.loads(manifest.read_text(encoding='utf8'))
    files=[{k:v for k,v in f.items() if k!='anchors'} for f in info['files']]
    for f in files:
        p=(ROOT/f['path']).resolve()
        if ROOT not in p.parents or digest(p)!=f['sha256']:raise ValueError('source changed')
    store=Store()
    run=store.register(info['fixture']['match_id'],files,
        dict(sample_rate=rate,engine=digest(__file__),coverage=digest(ROOT/'siege_ai_v2/coverage.py')),
        split=info['split'])
    print('run',run,flush=True)
    count=0
    while limit is None or count<limit:
        j=store.claim(run)
        if not j:break
        try:extract(store,j,files[j['period']-1],rate)
        except Exception as e:
            store.update(j,"status='failed',error=?",(type(e).__name__,))
            raise
        count+=1
        if count%8==0:print(count,flush=True)
    stats=dict(store.db.execute("""SELECT count(*) chunks,sum(status='done') completed,sum(elapsed) elapsed,
            sum(length(payload)) bytes FROM chunks WHERE run=?""",(run,)).fetchone())
    if stats['chunks']==stats['completed']:
        rows=list(store.observations(run))
        live=[r for r in rows if r['live']]
        stats.update(samples=len(rows),live=len(live),radar=sum(bool(r['radar']) for r in live),
                     camera=sum(sum(p[2]==0 for p in r['players'])>=5 and sum(p[2]==1 for p in r['players'])>=5 for r in live))
        save(LAB/f"observation-{rate}.json",dict(run=run,stats=stats,manifest=manifest.name))
    print(stats)
    store.close()
    return run

if __name__=='__main__':
    worker(LAB/'fixture-1653934.json',*map(int,sys.argv[1:]))
