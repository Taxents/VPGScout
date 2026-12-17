"""Source-only overhead name reads. Retain numeric matches, never raw video."""
from collections import defaultdict
import cv2
import numpy as np
from .lobby import key,names


def plates(frame):
    """Locate a PC badge and its adjacent line of text in a 720p source."""
    if frame.shape[:2]!=(720,1280):
        raise ValueError("expected 1280x720")
    mask=cv2.inRange(frame,(140,165,140),(255,255,255))
    stats=cv2.connectedComponentsWithStats(mask)[2][1:]
    for x,y,w,h,area in stats:
        if not (8<=w<=11 and 15<=h<=20 and area>=.52*w*h and 25<y<650 and 15<x<1200):
            continue
        if not np.any(mask[y+1:y+h,x+11:x+21],axis=1).sum()>=6:
            continue
        lo=x+23
        line=mask[y+5:y+14,lo:lo+127]
        cols=np.flatnonzero(line.any(axis=0))
        if not len(cols) or cols[0]>5:
            continue
        split=np.flatnonzero(np.diff(cols)>5)
        end=cols[split[0] if len(split) else -1]+1
        if end<13 or end>113 or np.count_nonzero(line[:,:end])<28:
            continue
        centre=(x+lo+end)/2
        crop=frame[y+3:y+17,lo:lo+end+2]
        gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
        gray=np.clip((gray.astype(float)-123)*2.1,0,255).astype(np.uint8)
        text=cv2.copyMakeBorder(255-gray,1,1,4,4,cv2.BORDER_CONSTANT,value=255)
        yield (centre*.75,(y+9)*.75),cv2.cvtColor(cv2.resize(text,None,fx=4,fy=4,interpolation=cv2.INTER_CUBIC),cv2.COLOR_GRAY2BGR)


def read(frames,ocr,first=0,table=None):
    crops=[]
    positions=[]
    for i,frame in enumerate(frames,first):
        for (x,y),crop in plates(frame):
            positions.append((i,x,y))
            crops.append(crop)
    if not crops:
        return []
    raw,_=ocr.text_recognizer(crops)
    if table is not None:
        # Alternate character widths compensate for narrow HUD lettering.
        # All renderings share one source measurement and one vote.
        variants=[raw]
        for stretch in (1.3,1.6):
            wide=[cv2.resize(c,None,fx=stretch,fy=1,interpolation=cv2.INTER_CUBIC) for c in crops]
            variants.append(ocr.text_recognizer(wide)[0])
        raw=[consensus(items,table) for items in zip(*variants,strict=True)]
    return [(*p,str(name),float(score)) for p,(name,score) in zip(positions,raw,strict=True)]


def consensus(items,table):
    eligible=[(name,q) for name,q in items if q>=.8 and key(name) in table]
    if len({table[key(name)] for name,q in eligible})!=1:
        return "",0.
    return max(eligible,key=lambda item:item[1])


def lookup_table(players,handles):
    table=defaultdict(set)
    for player in players:
        for _,raw in names(player,handles):
            value=key(raw)
            if len(value)>=4 and not value.isdigit():
                table[value].add(player["uid"])
    return {k:next(iter(ids)) for k,ids in table.items() if len(ids)==1}
