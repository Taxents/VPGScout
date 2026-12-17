"""Preserve weak, class-specific HUD peaks before cross-class suppression."""
import torch


def extract(scores):
    """Fixed-size records indexed by sample, colour minus four, and local peak."""
    colour=scores[:,4:]
    pooled=torch.nn.functional.max_pool2d(colour,5,1,2)
    valid=torch.where(colour==pooled,colour,0.)[:,:,11:117,13:211]
    q,index=valid.flatten(2).topk(6,dim=2)
    x=index%198+13
    y=index//198+11
    batch=torch.arange(len(scores),device=scores.device)[:,None,None]
    prob=scores.permute(0,2,3,1)[batch,y,x]
    own=prob[:,:,:,4:]
    best,label=own.max(-1)
    def byte(v):return (v*255).round()
    return torch.stack([x,y,byte(q),byte(own.sum(-1)),label+4,byte(best),byte(prob[:,:,:,1:4].amax(-1))],-1).byte().cpu().numpy()

