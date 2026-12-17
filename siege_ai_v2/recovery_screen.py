"""Recognize FC 27 interface graphics and lineup snapshots in source coordinates.

The mini-map, kickoff card and tactics diagram are different instruments. A
shirt number, display alias or an avatar attribute is never a platform ID.
No screen pixels or unrestricted OCR transcripts are persisted.
"""
from collections import defaultdict,Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import cv2
import numpy as np
from .recovery_signals import source_id,digest,encode
from .scouting_name_scan import guard,source_frames

ROLES=frozenset("GK LB LWB CB RB RWB LM CDM CM CAM RM LW LF CF RF RW ST".split())


def banner(im):
    """Match two lines of the sliding score card, not a single green pixel."""
    def bars(y):
        crop=im[y:y+24,410:1060]
        b,g,r=cv2.split(crop)
        mask=(g>143)&(cv2.subtract(g,r)>93)&(cv2.subtract(g,b)>25)
        if mask.sum()<45:return []
        boxes=cv2.connectedComponentsWithStats(mask.astype(np.uint8))[2][1:]
        return [(int(x+410),int(t+y),int(w)) for x,t,w,h,area in boxes
                if 16<=w<=66 and h<=8 and area>=35]
    high=bars(484)
    if not high:return
    low=bars(616)
    for x,y,w in high:
        if not 44<=w<=64:continue
        for a,b,n in low:
            if (not 15<=n<=29 or not 235<=x-a<=280 or not 128<=b-y<=138
                    or not any(abs(v-b)<5 and 83<=u-a<=99 and z>=43 for u,v,z in low)):
                continue
            # Left margin, right margin, bottom in 224x128 HUD coordinates.
            if a>757:return
            return [max(0,a-534),min(223,x+w-490),min(127,b+10-566)]


def menu_shape(im):
    if im.shape[:2]!=(720,1280):return False
    # Dark navigation area and a green diagram fading towards the goal line.
    b,g,r=cv2.split(im[110:410:5,172:618:5])
    if not .40<np.mean((g>54)&(g<157)&(cv2.subtract(g,r)>24)&(b>r))<1.:return False
    head=im[34:76:2,90:610:2]
    return np.mean(head)<74 and (head.min(axis=2)>165).sum()>=70 and im[150:398:4,:48:4].mean()<77


def norm(name):
    return re.sub("[^A-Z0-9]","",name.upper())


def diagram(blocks,scale=1.):
    """Parse only the titled squad view. Exclude overall ratings and the build panel."""
    words=[]
    for box,label,probability in blocks or []:
        x,y=np.mean(box,axis=0)/scale
        q=float(probability)
        if not (np.isfinite([x,y,q]).all() and .45<=q<=1.):continue
        words.append((round(float(x)),round(float(y)),norm(label),round(q,3)))
    if not any(w=="TEAMMANAGEMENT" and y<78 and q>.68 for x,y,w,q in words):return
    if not any(w=="SQUAD" and y<78 for x,y,w,q in words):return
    states=set()
    for x,y,w,q in words:
        if x>230 or y<418 or q<.65:continue
        if w.startswith("WITHOUTBALL"):states.add("without_ball")
        elif w.startswith("WITHBALL"):states.add("with_ball")
    if len(states)!=1:return
    spots=[]
    for x,y,w,q in words:
        if not (85<=x<=681 and 105<=y<=395 and w in ROLES):continue
        candidates=[(abs(v-y-24)+.65*abs(u-x-27),label,p) for u,v,label,p in words
                    if 5<=u-x<=50 and 15<=v-y<=35 and label not in ROLES
                    and label and not label.isdigit() and len(label)<=22]
        _,name,conf=min(candidates,default=(None,None,None))
        spots.append(dict(role=w,x=x+27,y=y,confidence=q,label=name,read=conf))
    if (not 8<=len(spots)<=11 or sum(v["role"]=="GK" for v in spots)!=1
            or sum(v["role"]=="CB" for v in spots)<2):return
    return dict(view=next(iter(states)),positions=sorted(spots,key=lambda r:(r["y"],r["x"])))


def read_menu(im,ocr):
    blocks,_=ocr(cv2.resize(im[:460,:760],None,fx=2.4,fy=2.4,interpolation=cv2.INTER_CUBIC),
                 use_cls=False)
    return diagram(blocks,2.4)


def mask(records,banners):
    """Exclude the moving card in HUD space. Preserve every out-of-card marker."""
    clean=list(records)
    removed=Counter()
    for t,(left,right,bottom) in banners.items():
        a=records[t]
        if len(a)==0:continue
        reject=(a[:,0]>=left)&(a[:,0]<=right)&(a[:,1]<=bottom)
        if reject.any():
            removed["frames"]+=1
            removed["markers"]+=int(reject.sum())
            clean[t]=a[~reject]
    return clean,dict(removed)


def view_context(im):
    """A low-cost check performed while the source stream is already open."""
    if im.shape!=(720,1280,3):raise ValueError("unexpected broadcast dimensions")
    return banner(im),menu_shape(im)

def version():
    return sha256(Path(__file__).read_bytes()).hexdigest()


def location(db,meta):
    return db.parent/"scouting-screen"/digest(source_id(meta))/version()


class Capture:
    def __init__(self):
        self.banners={}
        self.menus=[]
        self.last=-10
        self.reader=None

    def observe(self,t,frame):
        rect,screen=view_context(frame)
        if rect is not None:self.banners[t]=rect
        if not screen or t-self.last<6:return
        self.last=t
        if self.reader is None:
            from rapidocr_onnxruntime import RapidOCR
            self.reader=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)
        menu=read_menu(frame,self.reader)
        if menu:self.menus.append(dict(tick=t,**menu))

    def export(self):
        return dict(banners=self.banners,menus=self.menus)


def save(db,meta,parts):
    folder=location(db,meta)
    folder.mkdir(exist_ok=True,parents=True)
    spec=dict(source=source_id(meta),version=version(),schema=1)
    n=len(meta["frames"])//6*6
    value=dict(spec=spec,banners={},menus=[])
    count=0
    for a,b,cache in parts:
        if (a!=count or not a<b<=n or any(not a<=int(t)<b for t in cache["banners"])
                or any(not a<=p["tick"]<b for p in cache["menus"])):
            raise ValueError("unbound source context")
        count=b
        value["banners"].update({str(t):rect for t,rect in cache["banners"].items()})
        value["menus"].extend(cache["menus"])
    if count!=n:raise ValueError("incomplete screen observations")
    key=digest(value)
    temp=folder/(key+".partial")
    temp.write_bytes(gzip.compress(encode(value),compresslevel=2,mtime=0))
    temp.replace(folder/(key+".json.gz"))
    selected=folder/"active.partial"
    selected.write_text(key,encoding="ascii")
    selected.replace(folder/"active.txt")
    return load(db,meta)


def load(db,meta):
    folder=location(db,meta)
    selected=folder/"active.txt"
    if not selected.is_file():return
    key=selected.read_text(encoding="ascii")
    if not re.fullmatch("([a-f0-9]{64})",key):raise ValueError("bad screen context")
    value=json.loads(gzip.decompress((folder/(key+".json.gz")).read_bytes()))
    if (digest(value)!=key or value["spec"]!=dict(source=source_id(meta),version=version(),schema=1)):
        raise ValueError("unbound screen context")
    banners={int(t):rect for t,rect in value["banners"].items()}
    n=len(meta["frames"])//6*6
    if any(not (0<=t<n and 0<=l<=r<224 and 0<=b<128) for t,(l,r,b) in banners.items()):
        raise ValueError("invalid banner rectangle")
    if any(not 0<=row["tick"]<n for row in value["menus"]):raise ValueError("invalid menu tick")
    return dict(banners=banners,menus=value["menus"],checksum=key)


def collect(db,meta):
    """For archives captured before this observation was added to the main pass."""
    from .hls_streamer import resolve_twitch_hls_url
    guard()
    cv2.setNumThreads(1)
    cached=load(db,meta)
    if cached:return cached
    folder=location(db,meta)
    folder.mkdir(exist_ok=True,parents=True)
    n=len(meta["frames"])//6*6
    url=None
    parts=[]
    reader=Capture()
    for a in range(0,n,720):
        guard()
        b=min(n,a+720)
        dest=folder/f"{a:06d}.json"
        identity=[digest(source_id(meta)),folder.name,a,b]
        if dest.exists():
            packet=json.loads(dest.read_bytes())
            part=packet["content"]
            if packet["index"]!=identity or digest(part)!=packet["checksum"]:
                raise ValueError("incorrect screen block")
        else:
            if not url:url,_=resolve_twitch_hls_url(meta["vod"],prefer_height=720)
            reader.banners={}
            reader.menus=[]
            end=a
            for t,frame in enumerate(source_frames(url,meta["start"]+a/6,b-a),a):
                if t%120==0:guard()
                reader.observe(t,frame)
                end=t+1
            if end!=b:raise ValueError("short context block")
            part=json.loads(encode(reader.export()))
            tmp=dest.with_suffix(".partial")
            tmp.write_bytes(encode(dict(index=identity,content=part,checksum=digest(part))))
            tmp.replace(dest)
        parts.append([a,b,part])
        print("Context",meta["id"],b,n,len(part["banners"]),len(part["menus"]),flush=True)
    guard()
    return save(db,meta,parts)
