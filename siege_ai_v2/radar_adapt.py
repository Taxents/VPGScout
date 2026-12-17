"""Learn from short, unambiguous trajectories across the radar fade.
The second half and predefined review windows are excluded from adaptation.
"""
from collections import Counter,defaultdict
import json
import numpy as np
import torch
from torch.nn import functional as F
from .baseline import LAB,save,digest
from .radar_probe import crops
from .classic_radar import WEIGHTS,load,LABELS
from .gpu_bench import guard
from .train_radar import synth


def pseudo(rows):
    pts=[np.array([p for p in row if 13<=p[0]<=210 and 11<=p[1]<=116 and p[3]>=.53],float).reshape(-1,4) for row in rows]
    votes=defaultdict(set)
    for i,fr in enumerate(pts):
        hard=[int(k) for x,y,k,q in fr if k>=4 and q>=.96]
        if len(set(hard))<8:continue
        for j,(x,y,k,q) in enumerate(fr):
            if k<4 or q<.96 or hard.count(k)!=1:continue
            for sign in (-1,1):
                u=j
                for d in range(1,21):
                    t=i+sign*d
                    if t<0 or t>=len(rows) or not len(pts[t]):break
                    xy=pts[t-sign][u,:2]
                    dist=np.linalg.norm(pts[t][:,:2]-xy,axis=1)
                    v=dist.argmin()
                    if dist[v]>4.2 or (dist<dist[v]+2).sum()!=1:break
                    opposite=np.linalg.norm(pts[t-sign][:,:2]-pts[t][v,:2],axis=1)
                    if opposite.argmin()!=u or (opposite<opposite[u]+2).sum()!=1:break
                    u=v
                    if pts[t][v,2]<4:break
                    if not any(abs(t-p)<=45 for p in (350,940,2081)) and i>100:
                        votes[t,int(pts[t][v,0]),int(pts[t][v,1])].add(int(k))
    return [(t,x,y,next(iter(a))) for (t,x,y),a in votes.items() if len(a)==1]


def main():
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<9*1024**3:raise RuntimeError('GPU busy')
    torch.manual_seed(1973)
    records=json.loads((LAB/'symbols-v1.json').read_text())
    if records['weights']!=digest(WEIGHTS.with_name('flat-radar-v1.pt')):raise ValueError('wrong parent')
    examples=pseudo(records['rows'][:2300])
    frames=crops()
    print(len(examples),Counter(k for t,x,y,k in examples),flush=True)
    data=torch.from_numpy(np.stack([frames[t,y-7:y+8,x-7:x+8] for t,x,y,k in examples])).float().cuda().permute(0,3,1,2)
    labels=torch.tensor([k for t,x,y,k in examples],device='cuda')
    net=load('cuda',WEIGHTS.with_name('flat-radar-v1.pt'))
    net.train()
    opt=torch.optim.AdamW(net.parameters(),lr=.00022)
    for i in range(400):
        if i%50==0:guard()
        imgs,y=synth(36,'cuda')
        scores=net(imgs.contiguous(memory_format=torch.channels_last))
        ce=F.cross_entropy(scores,y,reduction='none')
        loss=(ce*(1-(-ce).exp())*torch.where(y>0,8.,1.)).mean()
        ids=torch.randint(0,len(examples),(128,),device='cuda')
        roi=data[ids]
        if i%2:roi=roi.flip(3)
        roi=roi+torch.randn_like(roi)*1.5+torch.randn((len(ids),3,1,1),device='cuda')*3
        # Freeze global batch statistics on object-centered samples.
        net.eval()
        logits=net((roi-90)/64)[:,:,7,7]
        fine=F.cross_entropy(logits,labels[ids],reduction='none')
        loss=loss+.10*fine.clamp(max=5.).mean()
        net.train()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
    path=WEIGHTS.with_name('flat-radar-v2.pt')
    if not torch.isfinite(loss):raise RuntimeError('Training failed')
    torch.save(net.eval().cpu().state_dict(),path)
    save(LAB/'radar-adaptation.json',dict(parent=records['weights'],weights=digest(path),n=len(examples),
         counts={LABELS[k]:v for k,v in Counter(k for t,x,y,k in examples).items()},steps=400))


if __name__=='__main__':main()
