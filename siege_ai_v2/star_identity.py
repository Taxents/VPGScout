"""Audit selected-player sightings. No writes to player paths or event ownership."""
from collections import Counter
from math import dist
import cv2
import numpy as np
from .lobby import key,ROLES
from .overhead import marker
from .pitch_projection import estimate


def gold(frame,u,v):
    if not (7<=u<953 and 21<=v<540):return 0
    patch=frame[v-20:v-6,u-7:u+8].astype(np.int16)
    b,g,r=cv2.split(patch)
    return int(np.count_nonzero((r>155)&(g>145)&(b<110)&(r-b>100)&(g-b>80)))


def identify(players,card,hud,start):
    if len(players)!=22 or len({p['uid'] for p in players})!=22 or len(card['slots'])!=11:return
    if card.get('side') not in (0,1) or sum(p['side']==card['side'] for p in players)!=11:return
    tags={}
    unknown=Counter()
    for i,text,q in hud:
        if q<.65:continue
        value=key(text)
        matches=[]
        for p in players:
            name=key(p['name'])
            number=value[:-len(name)]
            if len(name)>=3 and value.endswith(name) and number.isdigit() and 1<=int(number)<=99:
                matches.append((p['uid'],int(number)))
        if len(matches)>1:return
        if matches:
            if i in tags and tags[i]!=matches[0]:return
            tags[i]=matches[0]
        elif len(value)>=4 and value[0].isdigit():
            unknown[value]+=1
            if unknown[value]>=2:return
    if len(tags)<6 or len(set(tags.values()))!=1 or max(tags)-min(tags)<180:return
    uid,num=next(iter(tags.values()))
    p=next(p for p in players if p['uid']==uid)
    slots=[s for s in card['slots'] if s.get('uid')==uid]
    if len(slots)!=1 or p['side']!=card['side']:return
    s=slots[0]
    times=sorted(set(s.get('exact_times',())))
    if (s.get('conflict') or s['role'] not in ROLES or s.get('exact_reads',0)<2 or len(times)<2 or
            times[-1]>start or times[0]<start-180):return
    return dict(name=p['name'],uid=uid,number=num,role=s['role'],times=times,hud=sorted(tags))


def matches_at_frames(identity,marks,raw,frames):
    stars={i:pts[0] for i,row in enumerate(marks)
           if len(pts:=[p for p in row if p[-1]>=45])==1 and pts[0][0]>=4}
    count=Counter(p[0] for p in stars.values())
    if not count:return
    colour,total=count.most_common(1)[0]
    if total<30 or total<.97*len(stars):return
    out=[]
    for i,star in stars.items():
        if star[0]!=colour or star[1]<.7:continue
        if not any(abs(i-t)<=36 for t in identity['hud']):continue
        if not any(stars.get(j,[None])[0]==colour for j in (i-1,i+1)):continue
        anchors=[]
        radar={}
        for p in raw[i].tolist():
            if p[7]>=180 and p[6]>=4 and p[2]>=145:radar.setdefault(p[6],[]).append(p[:2])
        if len(radar.get(colour,()))!=1:continue
        pos=radar[colour][0]
        for k,points in radar.items():
            if k==colour or len(points)!=1:continue
            feet=[p[2:4] for p in marks[i] if p[0]==k and p[1]>=.7]
            if len(feet)==1:anchors.append([*feet[0],*points[0]])
        if len({tuple(a[:2]) for a in anchors})!=len(anchors):continue
        xy=estimate(anchors,*star[2:4],.0009)
        if not xy or dist(xy[:2],pos)>2.5:continue
        nearby=[p for p in frames[i][0] if dist(xy[:2],p[:2])<=3.5]
        if len(nearby)!=1 or not nearby[0][3] or nearby[0][:2]!=pos:continue
        out.append(dict(i=i,key=nearby[0][2],projected=list(xy[:2]),error=round(dist(xy[:2],pos),2),
                        anchors=len(anchors),hud=min(identity['hud'],key=lambda t:abs(t-i))))
    return colour,out


def sightings(identity,marks,raw,frames):
    result=matches_at_frames(identity,marks,raw,frames)
    if not result:return
    colour,out=result
    if len(out)>=3 and out[-1]['i']-out[0]['i']>=60:
        return dict(identity,colour=colour,sightings=out,analysis_eligible=False)


def review(players,card,start,store,boxes,raw,frames,progress,*,mark_rows=None):
    from rapidocr_onnxruntime import RapidOCR
    if not len(boxes)==len(raw)==len(frames)==len(store):return
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
    hud=[]
    for i in range(24,len(store),60):
        if progress and i%600==24:progress()
        im=cv2.resize(store[i],(960,540),interpolation=cv2.INTER_AREA)
        part=cv2.resize(im[31:46,741:862],None,fx=3,fy=3,interpolation=cv2.INTER_CUBIC)
        text,q=ocr.text_recognizer([part])[0][0]
        hud.append((i,text,q))
    identity=identify(players,card,hud,start)
    if not identity and mark_rows is None:return
    marks=[]
    for i,people in enumerate(boxes):
        if progress and i%120==0:progress()
        row=[]
        marks.append(row)
        if not people or len(frames[i][0])<5:continue
        im=store[i]
        h,w=im.shape[:2]
        im=cv2.resize(im,(960,540),interpolation=cv2.INTER_AREA)
        for b in people:
            x,y=round(b.foot_px[0]*960/w),round(b.foot_px[1]*540/h)
            height=round((b.y2-b.y1)*540/h)
            m=marker(im,x,y,height)
            if m:
                k,q,u,v=m
                row.append([k,q,x,y,height,u,v,gold(im,u,v)])
    if mark_rows is not None:mark_rows.extend(marks)
    if identity:return sightings(identity,marks,raw,frames)
