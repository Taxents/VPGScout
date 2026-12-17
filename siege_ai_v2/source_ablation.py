"""Source-rate experiment. Decode once per passage. No video or service URL is retained."""
import time, json
from datetime import datetime,timezone
import torch
import numpy as np
from .adapt_temporal import crops,guard,resolve_twitch_hls_url
from .classic_radar import load
from .colour_peaks import extract
from .baseline import LAB
from .check_star_identity import page
from .replay_motion import distance


def check():
    guard()
    torch.set_num_threads(3)
    model=load("cpu")
    d=page(LAB/"peak-review.html")
    tr=d["tracking"]
    url,_=resolve_twitch_hls_url(d["vod"],prefer_height=720)
    results=[]
    for role,first,last in [("RCB",1599,1614),("CAM",150,190),("RB",1255,1309),("RCB",4106,4118)]:
        symbol=next(s["symbol"] for s in tr["slots"] if s["role"]==role)
        start=first//6-2
        seconds=last//6-start+3
        t=time.perf_counter()
        images=list(crops(url,tr["start"]+start,seconds,hz=60,preroll=True))
        record=dict(role=role,first=first,last=last,start=tr["start"]+start,decode_seconds=time.perf_counter()-t,rates={})
        for hz in (6,12,15):
            guard()
            step=60//hz
            samples=images[step//2::step]
            ts=time.perf_counter()
            values=[]
            with torch.inference_mode():
                for j in range(0,len(samples),12):
                    batch=torch.from_numpy(np.stack(samples[j:j+12])).float().permute(0,3,1,2)
                    values.extend(extract(model((batch-90)/64).softmax(1)))
            elapsed=time.perf_counter()-ts
            raw=hits=0
            points=[]
            for j,row in enumerate(values):
                t=start*6+(j+.5)*6/hz-.5
                i=round(t)
                for k,x,y,_,q in tr["frames"][i]["team"]:
                    if q<.85:
                        continue
                    raw+=1
                    hits+=any(p>=120 and distance((u,v),(x,y))<=1.6 for u,v,p,*_ in row[k-4].tolist())
                if first-.5<=t<last+.5:
                    peaks=[[x,y,q] for x,y,q,total,label,_,other in row[symbol-4].tolist()
                           if label==symbol and q>=135 and total>=other]
                    points.append(peaks[0] if len(peaks)==1 else None)
            sustained=sum(bool(p and a and b and max(distance(a,p),distance(p,b))<=.65+9/hz)
                          for a,p,b in zip(points,points[1:],points[2:]))
            record["rates"][hz]=dict(seconds=elapsed,samples=len(points),strong=sum(p is not None for p in points),
                sustained=sustained,aligned=hits,raw=raw,peaks=points)
            print(role,first,hz,len(points),sustained,hits,raw,flush=True)
        results.append(record)
    path=LAB/datetime.now(timezone.utc).strftime("source-rates-%Y%m%dT%H%M%S%fZ.json")
    path.write_text(json.dumps(results,indent=2))
    print(path)


if __name__=="__main__":
    check()
