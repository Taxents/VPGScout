"""Recognise the white-triangle opponent palette without assuming a red opponent.

The primary pass keeps colour alternatives from individual frames. The independent
five-frame reader is applied to the original stream by recovery_signals. The two
readers share one observation budget when they reach recovery_fusion.
"""
import numpy as np


def screen(row):
    """Filter false colour peaks on turf and require local luminance for white."""
    if row.dtype!=np.uint8 or row.ndim!=2 or row.shape[1]!=13:
        raise ValueError("invalid single-frame radar observations")
    p=row.astype(np.int16)
    db,dg,dr=p[:,10:13].T-128
    disc=(p[:,2]>=175)&(p[:,7]>=92)&((dr-dg>=7)|(db-dg>=9)|(dg-dr>=8)|(np.maximum(dr,db)>15))
    white=(p[:,3]>=162)&(np.minimum(np.minimum(db,dg),dr)>=5)&(abs(db-dr)<50)
    ball=(p[:,4]>=195)&(dr>=14)&(dg>=8)&(dr-db>10)
    return row[disc|white|ball]


def formation(row):
    """Reserve layout decisions for high-opacity, two-sided formations."""
    white=row[(row[:,3]>=212)&(row[:,10:].min(1)>=166)]
    colours=row[(row[:,2]>=211)&(row[:,10:].max(1)>=180)]
    if not (6<=len(white)<=11 and 6<=len(colours)<=13):return
    if np.ptp(white[:,0])<25 or np.ptp(colours[:,0])<25:return
    return tuple(sorted(map(tuple,white[:,:2].tolist())))


def validate(records,live):
    if len(records)!=len(live):raise ValueError("different layout clock")
    clear={i:pts for i,(r,on) in enumerate(zip(records,live)) if on and (pts:=formation(r))}
    if (len(clear)<60 or len(set(clear.values()))<30 or len({i//120 for i in clear})<3):
        raise ValueError("unsupported radar layout")
    return len(clear)


def read(frames,live,guard):
    import torch
    from .classic_radar import detect,load
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<512*1024**2:
        raise ValueError("GPU unavailable for radar")
    reader=load("cuda")
    records=[]
    for i in range(0,len(frames),24):
        guard()
        batch=[frames[t][566:694,528:752].copy() for t in range(i,min(len(frames),i+24))]
        points=[]
        detect(reader,batch,observations=points)
        records.extend(map(screen,points))
    count=validate(records,live)
    print("White opponents",count,"clear samples",flush=True)
    return records
