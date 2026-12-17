"""Adapt the five-frame network to white triangles and ringed coloured discs.

Use only the first-half calibration interval. Neither player identities nor team
assignments are labels. Uncertain detections stay masked. Keep no image crops.
"""
import argparse
from pathlib import Path
import cv2
import numpy as np
import torch
from .adapt_temporal import crops,guard,resolve_twitch_hls_url
from .classic_radar import WEIGHTS,load,detect
from .train_recovery_radar import LAB,PARENT,SEED,digest,optimize

INTERVAL=("2952207287",6884,380)


def teachers(images):
    net=load("cuda",WEIGHTS)
    rows=[]
    for i in range(0,len(images),24):
        if i%240==0:guard()
        detect(net,images[i:i+24],observations=rows)
    return rows


def labels_for(row):
    """Only high-contrast shapes. Withhold achromatic terrain and dark edges."""
    p=row.astype(int)
    db,dg,dr=p[:,10:13].T-128
    disc=(p[:,2]>=211)&((dr-dg>=21)|(db-dg>=30)|(dg-dr>=18)|(np.maximum(dr,db)>77))
    white=(p[:,3]>=225)&(np.minimum(np.minimum(db,dg),dr)>=38)&(abs(db-dr)<49)
    ball=(p[:,4]>=190)&(dr>=50)&(dg>=30)&(dr-db>35)
    return [p[mask,:2] for mask in (disc,white,ball)]


def annotate(rows,labels,i):
    group=labels[i]
    if not (6<=len(group[0])<=13 and 7<=len(group[1])<=11 and len(group[2])<=1):
        return
    y=np.zeros((128,224),np.uint8)
    y[:11]=y[117:]=255
    y[:,:13]=y[:,211:]=255
    for x,v in rows[i][:,:2].tolist():
        cv2.circle(y,(x,v),4,255,-1)
    counts=[]
    for channel,pts in enumerate(group):
        if len(pts)==0:
            counts.append(0)
            continue
        def supported(frame):
            others=labels[frame][channel]
            if not len(others):return np.zeros(len(pts),bool)
            delta=pts[:,None]-others[None]
            return ((delta**2).sum(2)<=(60 if channel==2 else 17)).any(1)
        hits=supported(i-1).astype(int)+supported(i+1)
        keep=pts[hits>=(1 if channel==2 else 2)]
        counts.append(len(keep))
        for x,v in keep:
            cv2.circle(y,(int(x),int(v)),1,(4,1,2)[channel],-1)
    if 6<=counts[0]<=11 and 7<=counts[1]<=11:
        return y,counts


def prepare(source):
    vod,start,seconds=source
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    raw=list(crops(url,start,seconds,hz=6,preroll=True))
    bg=list(crops(url,start,115,hz=6,left=276,preroll=True))
    rows=teachers(raw)
    labels=list(map(labels_for,rows))
    ids,targets,counts=[],[],[]
    for i in range(2,len(rows)-2):
        if i%360==0:guard()
        example=annotate(rows,labels,i)
        if example is None:continue
        y,count=example
        ids.append(i)
        targets.append(y)
        counts.append(count)
    print("Teacher windows",len(ids),"labels",np.sum(counts,axis=0),flush=True)
    if len(ids)<140 or np.sum(counts,axis=0)[2]<60:
        raise ValueError("insufficient clear examples")
    def tensor(frames):
        return torch.from_numpy(np.stack(frames)).to("cuda").permute(0,3,1,2)
    return (tensor(raw),tensor(bg),torch.tensor(ids,device="cuda"),
            torch.from_numpy(np.stack(targets)).to("cuda")),dict(
            teacher=digest(WEIGHTS),labels=np.sum(counts,axis=0).tolist(),
            classes=["disc","white","ball"],preroll=True)


def train(dest,steps):
    guard()
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<3*1024**3:
        raise RuntimeError("no suitable idle GPU")
    prepared,metadata=prepare(INTERVAL)
    optimize(dest,steps,INTERVAL,PARENT,prepared,metadata=metadata)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--weights",type=Path,default=LAB/"white.pt")
    parser.add_argument("--steps",type=int,default=3000)
    args=parser.parse_args()
    train(args.weights,args.steps)
