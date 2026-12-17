"""Cross-broadcast shape observations. No transfer of player identities."""
import numpy as np
from scipy.spatial.distance import cdist


def classify(row):
    # Both temporal models use class 2 for own markers, 3 for opponents.
    return tuple(row[row[:,k]>=160,:2].astype(float) for k in (2,3))


def match(a,b,shift):
    if not len(a) or not len(b):return []
    d=cdist(a,b+shift)
    hits=[]
    for i,j in enumerate(d.argmin(axis=1)):
        v=d[i,j]
        if v>2 or (d[i]<v+1).sum()!=1 or (d[:,j]<v+1).sum()!=1:continue
        hits.append([*a[i].tolist(),*(b[j]+shift).tolist()])
    if len(hits)>11:return []
    return hits


def agreement(left,right,shift):
    if len(left)!=len(right) or len(left)<30:raise ValueError('Different or short shape timelines')
    a=list(map(classify,left))
    b=list(map(classify,right))
    rows=[]
    for i,fr in enumerate(a):
        rows.append([match(fr[k],b[i][1-k],shift) for k in (0,1)])
    tests=[]
    for k in (0,1):
        ids=range(9,len(a)-9)
        aligned=sum(len(rows[i][k]) for i in ids)
        delayed=max(sum(len(match(a[i][k],b[i+lag][1-k],shift)) for i in ids) for lag in (-9,9))
        wrong=sum(len(match(a[i][k],b[i][k],shift)) for i in ids)
        tests.append(dict(aligned=aligned,delayed=delayed,wrong_side=wrong))
    return dict(rows=rows,controls=tests)


def supported(result):
    n=len(result['rows'])-18
    return n>0 and all(c['aligned']>=2*n and c['aligned']>=3*max(c['delayed'],c['wrong_side'])
                         for c in result['controls'])


def infer(model,images,heartbeat):
    import torch
    from .radar_observations import extract
    if len(images)<3:raise ValueError('Short recording')
    padded=[images[0],*images,images[-1]]
    rows=[]
    with torch.inference_mode():
        for i in range(0,len(images),24):
            if i%96==0:heartbeat()
            block=padded[i:i+26]
            u=torch.from_numpy(np.stack(block)).to(next(model.parameters()).device).float().permute(0,3,1,2)
            x=(torch.cat((u[:-2],u[1:-1],u[2:]),1)-90)/64
            shape,colour=model(x.contiguous(memory_format=torch.channels_last))
            shape=shape.softmax(1)
            scores=torch.cat((shape[:,:4],shape[:,4:]*colour.softmax(1)),1)
            rows.extend(extract(scores,block[1:-1]))
    return rows

def compare_crops(primary,alternate,shift,heartbeat):
    """Optional diagnostic after geometric registration. Never feeds the tracker."""
    import torch
    from pathlib import Path
    from .temporal_radar import TemporalRadar
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<512*1024**2:
        return None
    if len(primary)!=len(alternate) or len(primary)!=192:return None
    net=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
    def read(name,images):
        path=Path(__file__).with_name('models')/f'pair-{name}-v1.pt'
        net.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
        return infer(net,images,heartbeat)
    result=agreement(read('triangles',primary),read('discs',alternate),shift)
    if not supported(result):return None
    return dict(result,version=1,analysis_eligible=False)

