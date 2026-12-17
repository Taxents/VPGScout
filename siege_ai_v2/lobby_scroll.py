"""Reconstruct sliding Clubs nameplates from short, position-stable lobby windows."""
import subprocess
import cv2
import numpy as np


def strip(frame,x,y):
    # The visible text area is ~61 pixels wide on a normalized 720p lobby.
    gray=cv2.cvtColor(frame[y-101:y-83,x-29:x+31],cv2.COLOR_BGR2GRAY)
    return np.clip((gray.astype(np.float32)-125)*2.1,0,255)


def offset(a,b):
    # A name may reverse at either end of the card. Test translations in both
    # directions and require one distinct peak before combining pixels.
    width=a.shape[1]
    padded=cv2.copyMakeBorder(a,0,0,width,width,cv2.BORDER_CONSTANT)
    cross=cv2.matchTemplate(padded,b,cv2.TM_CCORR)[0]
    shifts=np.arange(-width+23,width-22)
    sa=np.r_[0,np.cumsum((a*a).sum(axis=0))]
    sb=np.r_[0,np.cumsum((b*b).sum(axis=0))]
    ea=sa[np.minimum(width,width+shifts)]-sa[np.maximum(0,shifts)]
    eb=sb[np.minimum(width,width-shifts)]-sb[np.maximum(0,-shifts)]
    score=cross[width+shifts]/np.sqrt(np.maximum(ea*eb,1.))
    score[np.minimum(ea,eb)<400000]=0
    j=score.argmax()
    if score[j]<.83 or score[j]-score[np.abs(shifts-shifts[j])>2].max()<.055:return None
    return int(shifts[j])


def stitch(images):
    if not images:return
    # Choose the central reference with the widest reliable overlap. This
    # avoids integrating subpixel drift through consecutive compressions.
    reference=images[len(images)//2]
    shifts=[offset(reference,image) for image in images]
    if sum(s is not None for s in shifts)<len(images)*.65:
        return
    lo=min(s for s in shifts if s is not None)
    hi=max(s for s in shifts if s is not None)
    width=reference.shape[1]
    merged=np.zeros((reference.shape[0],width+hi-lo),np.float32)
    weights=np.zeros(merged.shape[1],np.float32)
    for shift,img in zip(shifts,images):
        if shift is None:continue
        region=slice(shift-lo,shift-lo+width)
        merged[:,region]+=img
        weights[region]+=1
    if np.min(weights)<1:return
    return np.clip(merged/weights,0,255).astype(np.uint8)


def sequence(url,start,duration=12,fps=4):
    from .hls_streamer import find_ffmpeg_exe
    # Reject truncated results and never create a disk copy. Bound memory by
    # requesting only the formation rectangle at low frame rate.
    if not 0<duration<=12 or not 1<=fps<=4 or start<0:raise ValueError('Invalid lobby interval')
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','6000000',
         '-ss',str(start),'-i',url,'-t',str(duration),'-an','-vf',
         f'fps={fps},scale=1280:720,crop=900:580:190:60','-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    try:
        proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=18,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except subprocess.TimeoutExpired:return
    if proc.returncode or len(proc.stdout)!=duration*fps*900*580*3:return
    for i,crop in enumerate(np.frombuffer(proc.stdout,np.uint8).reshape((-1,580,900,3))):
        frame=np.zeros((720,1280,3),np.uint8)
        frame[60:640,190:1090]=crop
        yield start+i/fps,frame



def final_stroke(word):
    """Distinguish a straight final stroke from a one with a visible shoulder.

    The normalized lobby font is 8–10 pixels high. Ignore clipped, fuzzy or
    connected characters. A stroke alone cannot tell lower-case L from upper-case I.
    """
    occupied=np.flatnonzero((word>=60).any(axis=0))
    if not len(occupied) or occupied[-1]>=word.shape[1]-2 or occupied[0]<2:return
    parts=np.split(occupied,np.flatnonzero(np.diff(occupied)>1)+1)
    if len(parts)<2 or not 2<=len(parts[-1])<=5:return
    glyph=word[:,parts[-1]].astype(float)
    rows=np.flatnonzero(glyph.max(axis=1)>=110)
    if not 8<=len(rows)<=10 or rows[-1]-rows[0]+1!=len(rows):return
    ink=glyph[rows]
    stem=ink[3:-1].mean(axis=0)
    if sum(stem>=95)!=2 or stem.max()<145:return
    if len(parts[-1])==2 and np.max(np.abs(ink-stem))<=42:return 'straight'
    if (len(parts[-1])>=3 and max(ink[:3,0])>=130 and max(ink[3:,0])<45
            and min(stem[-2:])>=115):return 'one'


def samples(frames,progress=None,seconds=4):
    """Each vote comes from a disjoint temporal span, never a repeated OCR pass."""
    from .lobby import positions,read_lobby
    if seconds not in (2,4):raise ValueError('Invalid voting interval')
    ocr=None
    group=[]
    votes=[]
    for t,frame in frames:
        if not group:
            if progress:progress()
            group_start=t
            baseline=[]
            if len(positions(frame))>=8:
                if ocr is None:
                    from rapidocr_onnxruntime import RapidOCR
                    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
                baseline=read_lobby(frame,ocr)
        points=positions(frame)
        stable=baseline and all(any(abs(x-s['x'])<=2 and abs(y-s['y'])<=2 for x,y in points)
                                for s in baseline)
        if not stable or t!=group_start+len(group)*.25:baseline=[]
        group.append([strip(frame,s['x'],s['y']) for s in baseline])
        if len(group)<4*seconds:continue
        cards=group
        group=[]
        if not baseline:continue
        # Reject a role/formation switch even when the spatial layout is unchanged.
        final=read_lobby(frame,ocr)
        if not all(any(s['role']==e['role'] and abs(e['x']-s['x'])<=2 and abs(e['y']-s['y'])<=2
                       for e in final) for s in baseline):continue
        if votes and {s['role'] for s in baseline}!={s['role'] for s in votes[-1][1]}:
            votes=[]
        images=[]
        slots=[]
        for slot,parts in zip(baseline,zip(*cards)):
            word=stitch(parts)
            if word is None:continue
            slot['stroke']=final_stroke(word)
            word=cv2.copyMakeBorder(word,0,0,5,5,cv2.BORDER_CONSTANT)
            images.append(cv2.cvtColor(cv2.resize(word,None,fx=3,fy=3,interpolation=cv2.INTER_CUBIC),
                                      cv2.COLOR_GRAY2BGR))
            slots.append(slot)
        if images:
            for slot,(text,confidence) in zip(slots,ocr.text_recognizer(images)[0],strict=True):
                if confidence>=.55 and text.strip():
                    slot.update(tag=text.strip(),quality=round(float(confidence),3),stitched=True)
        votes.append((group_start,baseline))
    return list(reversed(votes))

