"""Source observations for restart cameras and player panels at 720p.

Persist geometry, normalized shirt labels and a small set of game prompts.
No video, face images, audio, chat or unrestricted text is retained. The
instrument panel is a separate observation and cannot assign a touch.
"""
from collections import Counter,defaultdict
import argparse
from hashlib import sha256
import gzip
import json
from pathlib import Path
import re
import cv2
import numpy as np
from .scouting_name_scan import guard,source_frames,resolve_twitch_hls_url
from .recovery_signals import source_id,digest,encode
from .star_identity import gold


PROMPTS=("GREATPASS","GOODPASS","NICEPASS","GREATTHROUGHBALL","GOODTHROUGHBALL",
    "GREATCROSS","GOODCROSS","GREATSHOT","GOODSHOT","GREATSAVE","GOODSAVE",
    "GOODTACKLE","GREATTACKLE","INTERCEPTION","GREATINTERCEPTION","GOODINTERCEPTION",
    "GREATVISION","GOODVISION","GOAL","ASSIST","GOODASSIST","GREATASSIST",
    "GOODDRIBBLING","GREATDRIBBLING","GOODPOSITIONING","GREATPOSITIONING",
    "GOODCHALLENGE","GREATCHALLENGE","OFFSIDE","POORPASS","MISSEDCHANCE",
    "LOSTPOSSESSION","GIVEAWAY","BADPASS","LOSTBALL","POORPOSITIONING","BADPOSITIONING",
    "OUTOFPOSITION","STAYINPOSITION","KEEPYOURPOSITION","NICETRY","GREATGOAL","GOODGOAL",
    "LOSTTHEBALL","GOODHEADER","POORTIMING","TURNOVER","BALLRECOVERY","WONPOSSESSION",
    "MOVEWALLLEFT","MOVEWALLRIGHT","MOVEKEEPERLEFT","MOVEKEEPERRIGHT","JUMPWALL",
    "WALLCHARGE","CHANGEKICKTAKER","CALLFOR2NDPLAYER","USESETPIECE","SETPIECETACTICS",
    "INSIDEFOOTCURLED","CALLFOR2NDKICKTAKER","CALLFOR3RDKICKTAKER")


def pitch(im):
    x=im[134:612:6,108:1172:6].astype(np.int16)
    b,g,r=cv2.split(x)
    mask=(g>=b+11)&(g>=r+3)&(g>=52)
    return int(round(100*mask.mean()))


def front_goal(im):
    """Require a centred crossbar joined to two vertical posts near regulation aspect."""
    patch=im[120:419,293:987]
    white=cv2.inRange(patch,(160,160,160),(255,255,255))
    supported=cv2.morphologyEx(white,cv2.MORPH_CLOSE,np.ones((3,8),np.uint8))
    bars=cv2.morphologyEx(supported,cv2.MORPH_OPEN,np.ones((1,119),np.uint8))
    result=[]
    for x,y,w,h,area in cv2.connectedComponentsWithStats(bars)[2][1:].tolist():
        if not (195<=w<=524 and abs(x+w/2-347)<19 and 18<=y<=165 and h<=15):continue
        end=min(len(white),y+round(.34*w))
        if end-y<w*.26:continue
        a,b=x,x+w-1
        posts=[]
        for edge in (a,b):
            vertical=white[y:end,edge-12:edge+13]>0
            occupation=vertical.mean(0)
            if not len(occupation) or occupation.max()<.62:break
            columns=np.flatnonzero(occupation>=occupation.max()-.08)
            posts.append(round(edge-12+float(np.median(columns))))
        if len(posts)!=2 or abs(sum(posts)/2-347)>15:continue
        l,r=[k+293 for k in posts]
        centre=(r+l)/2
        y=y+120+h//2
        if not 185<r-l<545 or abs(centre-640)>14:continue
        result.append((l,r,y))
    if len(result)!=1:return None
    l,r,y=result[0]
    # The ball is brighter and less saturated than the surrounding turf.
    # Cap candidate count and keep the raw coordinates for temporal checks.
    top=max(195,y+round((r-l)*.23))
    roi=im[top:523,310:970]
    b,g,red=cv2.split(roi.astype(np.int16))
    ball=((b>124)&(g>145)&(red>125)&(g-b<47)&(g-red<42)).astype(np.uint8)
    peaks=[]
    for u,v,w,h,size in cv2.connectedComponentsWithStats(ball)[2][1:].tolist():
        if not (4<=w<=22 and 4<=h<=22 and .57*w<=h<=w*1.72 and size>=.42*w*h):continue
        x=310+u+w/2
        z=top+v+h/2
        peaks.append([x,z,w,h,size])
    peaks.sort(key=lambda t:(abs(t[0]-640)>23,-t[-1]))
    return [l,r,y,peaks[:24]]


def normalize(value):
    return re.sub("[^A-Z0-9]","",value.upper())


def label(value,side):
    """A shirt label has a number at the correct end of its HUD panel."""
    value=normalize(value)
    pattern=r"([1-9][0-9]?)([A-Z][A-Z0-9]{1,18})" if side!="right" else r"([A-Z][A-Z0-9]{1,18}?)([1-9][0-9]?)"
    match=re.fullmatch(pattern,value)
    if not match:return
    num,name=match.groups() if side!="right" else match.groups()[::-1]
    if sum(c.isalpha() for c in name)<2:return
    return [name,int(num)]


def coloured(roi):
    b,g,r=cv2.split(roi.astype(np.int16))
    return max(int(((g>125)&(g-r>54)&(g-b>15)).sum()),
               int(((r>140)&(r-g>60)&(r-b>40)).sum()))>=18


class Capture:
    def __init__(self):
        self.items=[]
        self.patches=[]
        self.reader=None
        self.last={}

    def observe(self,t,im,marks):
        if im.shape!=(720,1280,3):raise ValueError("unexpected source dimensions")
        stars=[]
        if marks:
            frame=cv2.resize(im,(960,540),interpolation=cv2.INTER_AREA)
            for hit in marks:
                u,v=hit[4:6]
                if (q:=gold(frame,u,v))>=25:stars.append([hit[1],hit[2],u,v,q])
        goal=front_goal(im)
        obs=dict(t=t,turf=pitch(im))
        if goal:obs["goal"]=goal
        if stars:obs["stars"]=stars
        self.items.append(obs)
        def request(kind,area,threshold=None):
            if threshold is not None and kind in self.last:
                previous,stamp=self.last[kind]
                if t-stamp<18 and cv2.absdiff(area,previous).mean()<threshold:return
            crop=area.copy()
            self.last[kind]=crop,t
            self.patches.append((obs,kind,crop))
        if t%30==0:request("owner",im[41:62,986:1152])
        if t%3==0:
            request("left",im[647:674,64:239],5.)
            request("right",im[647:674,1040:1217],5.)
        if not t%2:
            feedback=im[87:114,968:1238]
            if coloured(feedback):request("message",feedback)
        if t%6==0:
            # Defensive free kick panel. Test a single indicative row first.
            for k,(u,v,x,y) in enumerate(((1042,270,1205,293),(1040,311,1219,338),
                                          (976,607,1205,635),(1000,325,1238,351))):
                area=im[v:y,u:x]
                white=(area.min(2)>166).sum()
                if 38<=white<=1150 and area.mean()<120:request("control",area)

    def finish(self,ocr=None):
        if self.patches:
            if ocr is None:
                from rapidocr_onnxruntime import RapidOCR
                if self.reader is None:self.reader=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
                ocr=self.reader
            for i in range(0,len(self.patches),66):
                guard()
                group=self.patches[i:i+66]
                patches=[cv2.resize(p,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC) for _,_,p in group]
                words,_=ocr.text_recognizer(patches)
                for (obs,kind,_),(s,q) in zip(group,words,strict=True):
                    if float(q)<.54:continue
                    if kind in ("message","control"):
                        w=normalize(s)
                        if w in PROMPTS:obs.setdefault("prompts",[]).append([w,round(float(q),3)])
                    elif tag:=label(s,kind):
                        obs[kind]=[*tag,round(float(q),3)]
        self.patches=[]
        out,self.items=self.items,[]
        return out


def version():
    return sha256(Path(__file__).read_bytes()+Path(__file__).with_name("star_identity.py").read_bytes()).hexdigest()


def location(db,meta):
    return db.parent/"scouting-instruments"/digest(source_id(meta))/version()


def validate(rows,a,b):
    if len(rows)!=b-a:raise ValueError("incomplete instrument range")
    for t,row in enumerate(rows,a):
        if row["t"]!=t or not 0<=row["turf"]<=100:raise ValueError("instrument clock mismatch")
        if any(s not in PROMPTS or not .54<=q<=1 for s,q in row.get("prompts",[])):
            raise ValueError("invalid interface cue")
        for key in ("owner","left","right"):
            if key not in row:continue
            name,number,q=row[key]
            if not (re.fullmatch("[A-Z][A-Z0-9]{1,18}",name) and type(number)==int and
                    1<=number<=99 and .54<=q<=1):raise ValueError("invalid panel observation")
        if row.get("goal"):
            l,r,y,candidates=row["goal"]
            if not (0<=l<r<1280 and 80<y<420 and len(candidates)<=24
                    and all(0<u<1280 and y<v<720 and 0<w<25 and 0<h<25 and n>0
                    for u,v,w,h,n in candidates)):raise ValueError("invalid front view")
        for idx,c,u,v,q in row.get("stars",[]):
            if not (type(idx)==int and idx>=0 and 0<=u<960 and 0<=v<540 and 25<=q<=210):
                raise ValueError("invalid gold geometry")


def save(db,meta,parts):
    folder=location(db,meta)
    folder.mkdir(exist_ok=True,parents=True)
    total=len(meta["frames"])//6*6
    value=dict(source=source_id(meta),version=version(),rows=[])
    for a,b,rows in parts:
        if a!=len(value["rows"]):raise ValueError("unordered instrument blocks")
        validate(rows,a,b)
        value["rows"].extend(rows)
    if len(value["rows"])!=total:raise ValueError("incomplete instrument stream")
    key=digest(value)
    tmp=folder/(key+".partial")
    tmp.write_bytes(gzip.compress(encode(value),compresslevel=2,mtime=0))
    tmp.replace(folder/(key+".json.gz"))
    pointer=folder/"active.partial"
    pointer.write_text(key,encoding="ascii")
    pointer.replace(folder/"active.txt")
    return load(db,meta)


def load(db,meta):
    base=location(db,meta)
    selected=base/"active.txt"
    if not selected.is_file():return
    key=selected.read_text(encoding="ascii")
    if not re.fullmatch("[0-9a-f]{64}",key):raise ValueError("invalid instrument revision")
    value=json.loads(gzip.decompress((base/(key+".json.gz")).read_bytes()))
    if digest(value)!=key or value["source"]!=source_id(meta) or value["version"]!=version():
        raise ValueError("wrong broadcast instruments")
    validate(value["rows"],0,len(meta["frames"])//6*6)
    return dict(rows=value["rows"],checksum=key)


def collect(db,meta,signals):
    """Recover a missing sidecar for broadcasts captured before the combined reader."""
    guard()
    cv2.setNumThreads(1)
    if cached:=load(db,meta):return cached
    root=location(db,meta)
    root.mkdir(exist_ok=True,parents=True)
    count=len(meta["frames"])//6*6
    marks=defaultdict(list)
    for r in signals["marks"]:marks[r[0]].append(r)
    panel=Capture()
    url=None
    parts=[]
    original=version()
    for a in range(0,count,360):
        guard()
        b=min(count,a+360)
        file=root/f"{a:06d}.json.gz"
        rows=None
        if file.is_file():
            try:
                payload=json.loads(gzip.decompress(file.read_bytes()))
                if payload["signature"]==digest([source_id(meta),original,a,b,payload["rows"]]):
                    validate(payload["rows"],a,b)
                    rows=payload["rows"]
            except (OSError,ValueError,TypeError,KeyError,EOFError):
                rows=None
        if rows is None:
            if url is None:url,_=resolve_twitch_hls_url(meta["vod"],prefer_height=720)
            for t,frame in enumerate(source_frames(url,meta["start"]+a/6,b-a),a):
                panel.observe(t,frame,marks[t])
            rows=panel.finish()
            validate(rows,a,b)
            raw=dict(signature=digest([source_id(meta),original,a,b,rows]),rows=rows)
            tmp=file.with_suffix(".partial")
            tmp.write_bytes(gzip.compress(encode(raw),compresslevel=2,mtime=0))
            tmp.replace(file)
        parts.append((a,b,rows))
        print(meta["id"],b,count,sum("goal" in r for r in rows),sum("stars" in r for r in rows),
              Counter(s for r in rows for s,q in r.get("prompts",[])),flush=True)
    if version()!=original:raise ValueError("instrument reader changed")
    return save(db,meta,parts)


if __name__=="__main__":
    from .scouting_audit import DB
    from .recovery_benchmark import read
    from .recovery_signals import load as bound
    parser=argparse.ArgumentParser()
    parser.add_argument("sources",nargs="+",type=Path)
    parser.add_argument("--db",type=Path,default=DB)
    args=parser.parse_args()
    for path in args.sources:
        d,_=read(path)
        collect(args.db,d,bound(args.db,d,source=path))
