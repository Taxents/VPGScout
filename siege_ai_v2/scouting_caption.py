"""Identify the small text centered over a controller, with or without a platform icon.

A kit name can differ from its owner's account and cannot resolve an ambiguous
roster on its own. Preserve the format and the source measurements for review.
"""
from collections import Counter,defaultdict
import cv2
import numpy as np
from .lobby import key
from .recovery_ctc import evaluate,summarize


def crop_at(image,x,y):
    """Controller base is in 720p source pixels. The icon occupies 21-23 px."""
    if x<85 or x+86>=1280 or y<28 or y>667:return
    return crop_patch(image[y-26:y-3,x-85:x+86])


def aligned_caption(patch):
    """Choose the observed text baseline above a pointer before OCR.

    The compact HUD puts the short shirt label four 720p rows lower than the
    regular HUD. Picking a baseline from brightness alone can also shift a
    platform badge. Only consider the lower one on an isolated short line.
    Input is the 27x171 BGR strip starting 26 pixels above the pointer.
    """
    if patch.shape!=(27,171,3):
        return
    middle=cv2.inRange(patch[6:21,73:98],(132,157,132),(255,255,255))
    rows=np.flatnonzero(np.count_nonzero(middle,axis=1)>=3)+6
    if (3<=len(rows)<=7 and rows[0]>=11 and rows[-1]<=19
            and rows[-1]-rows[0]<=6 and rows.mean()>=14):
        result=crop_patch(patch[4:],compact=True)
        if result is not None:
            return result
    return crop_patch(patch[:23])


def crop_patch(patch,*,compact=False):
    """Shared 23x171 BGR caption check for either camera decoder."""
    if patch.shape!=(23,171,3):return
    mask=cv2.inRange(patch,(132,157,132),(255,255,255))
    band=mask[8:17]
    if cv2.countNonZero(band[:,73:98])<14:return
    # Consolidate glyphs and small spaces. Reject strips without a centered
    # line, or where the pitch markings intersect the text.
    cols=np.flatnonzero(band.any(axis=0))
    left=cols[np.flatnonzero(cols<=87)[-1]] if len(cols) and cols[0]<=87 else 0
    if left<80:return
    gaps=np.flatnonzero(np.diff(cols)>5)
    before=gaps[cols[gaps]<left]
    after=gaps[cols[gaps]>=left]
    a=int(cols[before[-1]+1] if len(before) else cols[0])
    b=int(cols[after[0]] if len(after) else cols[-1])+1
    if not 12<=b-a<=144 or abs(a+b-171)>7:return
    if cv2.countNonZero(band[:,a:b])<31:return
    # PC monitor, console/gamepad or no badge. Exclude lower triangle tips.
    top=mask[:8,a:min(a+24,b)]
    lower=mask[17:,a:min(a+24,b)]
    badge=(cv2.countNonZero(top)>=15 and cv2.countNonZero(lower)>=12 and
           np.count_nonzero(top.any(0))>=10)
    if badge:
        if compact:return
        start=a+23
        if b-start<12 or cv2.countNonZero(band[:,start:b])<28:return
        kind="platform"
        center=12 if cv2.countNonZero(top[:,:8])>=24 else 13
    else:
        if cv2.countNonZero(mask[:7,a:b])>14 or cv2.countNonZero(mask[18:,a:b])>14:return
        start=a
        kind="caption"
        center=11
    line=band[:,start:b]
    if np.count_nonzero(line.any(0))<.64*line.shape[1]:return
    if cv2.countNonZero(mask[:6,start+2:b])>15:return
    source=patch[center-5:center+6,start-1:b+1]
    if compact:
        # Five-pixel glyphs have little contrast after video resampling.
        # Estimate the local background and line intensity without using
        # the roster. A thin field marking must not define the white point.
        signal=source.mean(2,dtype=np.float32)
        lo,hi=np.percentile(signal,[35,96])
        if hi-lo<24:return
        text=255-np.clip((signal-lo)*(250/(hi-lo)),0,255).astype(np.uint8)
        border,factor=3,5
    else:
        # The green channel is unreliable over turf. Use the darker of the red
        # and blue channels to retrieve the light strokes over bright grass.
        signal=cv2.min(source[:,:,0],source[:,:,2])
        text=255-cv2.convertScaleAbs(np.maximum(signal,92),alpha=1.85,beta=-92*1.85)
        border,factor=4,4
    text=cv2.copyMakeBorder(text,2,2,border,border,cv2.BORDER_CONSTANT,value=255)
    crop=cv2.resize(text,None,fx=factor,fy=factor,interpolation=cv2.INTER_CUBIC)
    return kind,cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR)


def targets(frame,marks,stars=()):
    if frame.shape[:2]!=(720,1280):raise ValueError("unexpected HUD size")
    badges={(c,u,v) for ix,c,u,v,area in stars if area>=45}
    seen=set()
    for t,ix,c,q,u,v in marks:
        if (u,v) in seen or q<.64:continue
        seen.add((u,v))
        x,y=round(4*u/3),round(4*v/3)
        shift=18 if (c,u,v) in badges else 0
        result=crop_at(frame,x,y-shift)
        if result is None:continue
        kind,crop=result
        # The geometric reader expects the physical marker to be 10px below
        # the virtual name center, including when a gold star separates them.
        yield dict(tick=t,x=u,y=v-10,colour=c,kind=kind,star=bool(shift)),crop


def recognize(samples,ocr,table,guard,debug=None):
    if not samples:return []
    positions,crops=zip(*samples)
    variants=[]
    for stretch in (1,1.26,1.56):
        guard()
        wide=crops if stretch==1 else [cv2.resize(c,None,fx=stretch,fy=1,interpolation=cv2.INTER_CUBIC)
                                      for c in crops]
        variants.append(evaluate(ocr.text_recognizer,wide,table))
    result=[]
    for entry,parts in zip(positions,zip(*variants,strict=True),strict=True):
        label=summarize(parts,table)
        q=max(v[1] for v in parts)
        words=Counter(key(v[0]) for v in parts if v[1]>=.57 and 3<=len(key(v[0]))<=20)
        text=next((w for w,n in words.items() if n>=2),None)
        if debug:debug(entry,parts,label,text)
        if not (label["exact"] or label["candidate"] or text and q>=.68):continue
        result.append(dict(entry,**label,tag=text))
    return result


def combined(existing,extra):
    """Same name at the same triangle on the same broadcast is one observation."""
    rows=defaultdict(list)
    for r in existing:rows[r["tick"]].append(r)
    for h in extra:
        hits=rows[h["tick"]]
        near=[i for i,r in enumerate(hits) if abs(h["x"]-r["x"])<=5 and abs(h["y"]-r["y"])<=5]
        if not near:
            hits.append(h)
            continue
        if len(near)!=1:continue
        i=near[0]
        r=hits[i]
        uids={z[k] for z in (h,r) for k in ("candidate","exact") if z[k]}
        if h["conflict"] or r["conflict"] or len(uids)>1:
            hits[i]=dict(r,conflict=True)
        elif not r["exact"] and (h["exact"] or not r["candidate"]):
            hits[i]=h
    return [h for t in sorted(rows) for h in rows[t]]
