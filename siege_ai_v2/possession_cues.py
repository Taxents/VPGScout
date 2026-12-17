"""Additional camera evidence for changes of control. No OCR or name inference."""
import math
import cv2
import numpy as np


def captions(image):
    """Locate a short bright row of text. Colour and position checks follow on the bodies."""
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    # A compressed caption can be only four pixels tall and ten pixels wide.
    light=cv2.threshold(gray,134,255,cv2.THRESH_BINARY)[1]
    light[:72,:198]=0
    light[:105,716:]=0
    light[456:]=0
    light[:30]=0
    joined=cv2.dilate(light,np.ones((1,5),np.uint8))
    groups=np.array([cv2.boundingRect(c) for c in cv2.findContours(joined,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]])
    if not len(groups):return []
    out=[]
    for x,y,w,h in groups[(groups[:,2]>=13)&(groups[:,2]<=88)&
                          (groups[:,3]>=4)&(groups[:,3]<=7)].tolist():
        glyph=light[y:y+h,x+2:x+w-2]
        n=cv2.countNonZero(glyph)
        if not .26<=n/glyph.size<=.95:continue
        if sum(np.any(glyph,axis=0))<.64*(w-4):continue
        block=gray[y:y+h,x+2:x+w-2]
        if np.mean(block)>197 or np.mean(np.abs(np.diff(block.astype('int16'),axis=1)))<10:continue
        out.append([x+w//2,y+h//2,w-4,h])
    return out


def resolve(tags,bodies):
    """Associate text with one player. Reject overlapping and displaced candidates."""
    out=[]
    for x,y,w,h in tags:
        ranks=[]
        for u,v,r,side in bodies:
            depth=v-r-y
            if r<14 or not 11<=depth<=34 or abs(x-u)>max(9,.29*r):continue
            d=math.hypot(x-u,depth-22)
            if d<12:ranks.append((d,side,u,v,r))
        ranks.sort()
        if not ranks or (len(ranks)>1 and ranks[1][0]-ranks[0][0]<5):continue
        _,side,u,v,r=ranks[0]
        out.append([side,u,v,r,x,y,w])
    if len(out)==1:return out[0]



def windows(detail):
    fps=detail['fps']
    frames=set()
    for change in detail['changes']:
        a=round(change['previous_s']*fps)
        b=round(change['timestamp_s']*fps)
        frames.update(range(max(0,a-round(1.5*fps)),min(len(detail['live']),b+round(1.5*fps)+1)))
    return sorted(i for i in frames if detail['live'][i])


def collect(detail,players,frames):
    """Use the cheaper existing controller icons on broadcasts that consistently show them."""
    import time
    begin=time.perf_counter()
    if not len(players)==len(frames)==len(detail['live']):raise ValueError('Cue timeline mismatch')
    indices=windows(detail)
    marked={i for i,_,mark in detail['context'] if mark}
    tags=[]
    scanned=0
    if len(marked.intersection(indices))<.12*len(indices):
        for i in indices:
            if not players[i]:continue
            image=frames[i]
            if image.shape[:2]!=(540,960):
                image=cv2.resize(image,(960,540),interpolation=cv2.INTER_AREA)
            tag=resolve(captions(image),players[i])
            if tag:tags.append([i,*tag])
            scanned+=1
    detail.update(cue_version=1,active_tags=tags)
    return dict(windows=len(indices),scanned=scanned,tags=len(tags),elapsed_s=round(time.perf_counter()-begin,4))

