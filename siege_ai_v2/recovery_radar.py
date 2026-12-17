"""Five-frame low-opacity HUD reader. Emits independent peaks, never player IDs."""
from pathlib import Path
import numpy as np

MODEL=Path(__file__).with_name("models")/"recovery-discs-v1.pt"
PARENT=MODEL.with_name("red-triangles-v1.pt")
RADIUS=2


def model(weights=None,device="cuda",parent=PARENT):
    import torch
    from .temporal_radar import TemporalRadar
    net=TemporalRadar()
    conv=torch.nn.Conv2d(15,40,3,padding=1,bias=False)
    if weights is None:
        net.load_state_dict(torch.load(parent,weights_only=True,map_location="cpu"))
        with torch.no_grad():
            conv.weight.zero_()
            conv.weight[:,3:12]=net.body[0].weight
    net.body[0]=conv
    if weights is not None:
        net.load_state_dict(torch.load(weights,weights_only=True,map_location="cpu"))
    return net.to(device,memory_format=torch.channels_last).eval()


def infer(net,images):
    """Output excludes the two context frames at either end."""
    import torch
    from .radar_observations import extract
    if len(images)<5:
        raise ValueError("two adjacent frames required")
    with torch.inference_mode():
        inp=torch.from_numpy(np.stack(images)).to(next(net.parameters()).device).float().permute(0,3,1,2)
        u=torch.cat([inp[i:i+len(images)-4] for i in range(5)],1)
        shape,_=net(((u-90)/64).contiguous(memory_format=torch.channels_last))
        # The auxiliary reader has no trained colour head. Store shape only.
        out=shape.softmax(1)
        scores=torch.cat((out,torch.zeros_like(out[:,:1])),1)
        peaks=extract(scores,images[2:-2])
        for p in peaks:
            p[:,6:10]=0
        return peaks


def stream(net,images,guard,batch=24):
    """Use the same temporal context across batch boundaries, retain no pixels."""
    if batch<1:
        raise ValueError("invalid batch")
    buf=[]
    for im in images:
        if not buf:
            buf=[im]*RADIUS
        buf.append(im)
        if len(buf)>=batch+4:
            guard()
            yield from infer(net,buf)
            buf=buf[-4:]
    if buf and len(buf)>2:
        guard()
        yield from infer(net,buf+[buf[-1]]*2)


def tracks(records,live,cuts,*,strict=False):
    """Rank distinct two-sided sightings. No synthetic radar positions.

    A source frame contributes once. Weak candidates require agreement in both
    time directions and a plausible acceleration. Reject competing assignments
    with similar costs or a crowded scene with no clearly ranked subset.
    """
    from scipy.spatial.distance import cdist
    from scipy.optimize import linear_sum_assignment
    if len(records)!=len(live):
        raise ValueError("unbound HUD detections")
    cuts=set(cuts)
    chosen=[[[],[]] for _ in live]
    for side in range(2):
        col=side+2
        peaks=[a[a[:,col]>=115][:,[0,1,col]].astype(float) if ok else np.empty((0,3))
               for a,ok in zip(records,live)]
        left=[{} for _ in live]
        right=[{} for _ in live]
        for t,(a,b) in enumerate(zip(peaks,peaks[1:]),1):
            if t in cuts or not len(a) or not len(b):continue
            cost=cdist(a[:,:2],b[:,:2])
            value=cost+(510-a[:,2,None]-b[:,2])*.006
            ii,jj=linear_sum_assignment(np.where(cost<=4.2,value,100))
            for i,j in zip(ii,jj):
                if cost[i,j]>4.2:continue
                if np.sum(value[i]<value[i,j]+.45)>1 or np.sum(value[:,j]<value[i,j]+.45)>1:
                    continue
                left[t][j]=i
                right[t-1][i]=j
        for t,row in enumerate(peaks):
            keep=[]
            for i,(x,y,q) in enumerate(row):
                a,b=left[t].get(i),right[t].get(i)
                if a is None or b is None:
                    # The subsequent track builder checks continuity again.
                    # Keep secure one-sided endpoints at a cut or short dropout.
                    if not strict and q>=211 and (a is not None or b is not None):
                        keep.append((q-9,(int(x),int(y),int(q))))
                    continue
                prev,post=peaks[t-1][a],peaks[t+1][b]
                bend=np.linalg.norm(prev[:2]+post[:2]-2*row[i,:2])
                if bend>3.6:continue
                scores=[prev[2],q,post[2]]
                if a in left[t-1]:scores.append(peaks[t-2][left[t-1][a],2])
                if b in right[t+1]:scores.append(peaks[t+2][right[t+1][b],2])
                avg=sum(scores)/len(scores)
                if avg<180 or (q<170 and (len(scores)<5 or avg<195)):continue
                rank=.45*q+.55*avg-6*bend+3*len(scores)
                keep.append((rank,(int(x),int(y),int(q))))
            keep.sort(reverse=True)
            if len(keep)>11:
                # Do not force the weakest two into an arbitrary order.
                floor=keep[11][0]+8
                keep=[r for r in keep if r[0]>=floor]
            chosen[t][side]=[p for _,p in keep]
    return chosen
