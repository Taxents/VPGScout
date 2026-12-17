"""Mask measured player paths and validate on entire disjoint club groups.

Only anonymous solver coordinates are used as targets. They support a
repeatability test, not a claim about true identities or certified metres.
"""
from pathlib import Path
import argparse
import json
import numpy as np
from .recovery_estimate import BUCKETS,extract,features,predict,magnitude
from .recovery_benchmark import read
from .scouting_audit import DB,reader
from .scouting_name_scan import guard
from contextlib import closing


def disjoint(clubs):
    """Connected components keep repeated teams in one holdout."""
    remaining=set(clubs)
    while remaining:
        group={min(remaining)}
        while True:
            participants=set().union(*(set(clubs[k]) for k in group))
            more={k for k in remaining-group if participants.intersection(clubs[k])}
            if not more:break
            group.update(more)
        remaining-=group
        yield sorted(group)


def examples(fs,seed,size=78000):
    state=extract(fs)
    x,_,_,cut,phase=state
    pos=x[:,:22]
    rng=np.random.default_rng(seed)
    paired=np.isfinite(pos[:,:,0])
    step=magnitude(np.diff(pos,axis=0))
    smooth=paired.copy()
    smooth[1:]&=(step<2.1)|~paired[:-1]
    # Require observed anchors at both ends, several confirmations inside
    # a gap and no discontinuity between consecutive visible observations.
    valid=np.vstack([np.zeros((1,22)),paired.cumsum(0)])
    breaks=np.vstack([np.zeros((1,22)),(paired&~smooth).cumsum(0)])
    starts,players=np.where(paired)
    outputs=[]
    for batch in range(23):
        if batch%4==0:guard()
        ix=rng.integers(len(starts),size=16000)
        a=starts[ix]
        j=players[ix]
        bucket=rng.integers(len(BUCKETS),size=len(ix))
        low=np.r_[0,BUCKETS[:-1]][bucket]+1
        length=rng.integers(low,BUCKETS[bucket]+1)
        b=a+length*rng.choice([-1,1],size=len(ix))
        ok=(b>=0)&(b<len(fs))
        a,b,j=a[ok],b[ok],j[ok]
        lo,hi=np.minimum(a,b),np.maximum(a,b)
        good=paired[b,j]&(cut[a]==cut[b])&(breaks[hi+1,j]==breaks[lo+1,j])
        good&=(valid[hi+1,j]-valid[lo,j]>=.63*(hi-lo+1))
        good&=(magnitude(pos[a,j]-pos[b,j])<1.92*(hi-lo)+.1)
        a,b,j=a[good],b[good],j[good]
        # Hold calibration is separated in time. Keep a margin on both
        # sides so a target cannot appear in the training histories.
        fold=len(fs)*.73
        part=np.where(np.maximum(a,b)<fold-10,0,np.where(np.minimum(a,b)>fold+10,1,2))
        inputs,candidates,valids=features(state,a,b,j,rng=rng)
        ok=valids&(part<2)
        y=pos[b,j]-pos[a,j]
        w=np.abs(a-b)
        outputs.append(tuple(v[ok]for v in (inputs,candidates,y,w,part,a,b,j)))
        if sum(len(r[0]) for r in outputs)>=size:break
    arrays=[np.concatenate(values) for values in zip(*outputs)]
    _,ix=np.unique(np.stack(arrays[-3:],axis=-1),axis=0,return_index=True)
    ix=rng.permutation(ix)[:size]
    return tuple(v[ix]for v in arrays[:5])


def score(out,y,thresholds=(1.65,2.4)):
    pred,r,choices,h=out
    err=magnitude(pred-y)
    hold=magnitude(y)
    long=magnitude(choices[:,3]-y)
    damp=magnitude(choices[:,1]*(2*(1-.5**h)/h)[:,None]-y)
    local=magnitude(choices[:,4]-y)
    def summary(v):
        return [round(float(f),3) for f in (np.mean(v),np.median(v),np.quantile(v,.9))]
    report=dict(n=len(y),estimate=summary(err),fixed=summary(hold),linear=summary(long),
                damped=summary(damp),unit=summary(local),coverage=round(float(np.mean(err<=r)),4))
    for lim in thresholds:
        use=r<=lim
        if not use.any():continue
        report[str(lim)]=dict(n=int(use.sum()),error=summary(err[use]),fixed=summary(hold[use]),
                              inside=round(float(np.mean(err[use]<=lim)),4))
    return report


def learn(x,candidates,y,h,seed,iters):
    import torch
    from torch import nn
    torch.manual_seed(seed)
    device="cuda" if torch.cuda.is_available() else "cpu"
    if device=="cpu":torch.set_num_threads(3)
    print("fit",device,len(x),flush=True)
    net=nn.Sequential(nn.Linear(x.shape[1],80),nn.ReLU(),nn.Linear(80,48),nn.ReLU(),
                      nn.Linear(48,candidates.shape[1]+1)).to(device)
    optimizer=torch.optim.AdamW(net.parameters(),lr=.004,weight_decay=.003)
    x,choices,y,h=[torch.as_tensor(v,dtype=torch.float32,device=device) for v in (x,candidates,y,h)]
    for step in range(iters):
        if step%210==0:guard()
        if step==int(.76*iters):optimizer.param_groups[0]["lr"]=.001
        ix=torch.randint(len(x),(1024,),device=device)
        p=net(x[ix])
        weights=p[:,:-1].softmax(-1)
        pred=(choices[ix]*weights[:,:,None]).sum(1)
        scale=.55+.47*h[ix]
        e=(pred-y[ix]).norm(dim=1)/scale
        q=torch.nn.functional.softplus(p[:,-1])
        diff=e.detach()-q
        quantile=torch.maximum(.9*diff,-.1*diff)
        objective=torch.sqrt(e.square()+.14**2).mean()+.8*quantile.mean()
        optimizer.zero_grad(set_to_none=True)
        objective.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(),5.)
        optimizer.step()
    out={}
    for i,layer in enumerate([net[0],net[2],net[4]]):
        out[str(i)+"w"]=layer.weight.detach().cpu().numpy()
        out[str(i)+"b"]=layer.bias.detach().cpu().numpy()
    return out


def train(paths,target,report,db=DB,iters=3600,size=78000):
    guard()
    clubs={}
    samples={}
    sources={}
    with closing(reader(db)) as c:
        for i,path in enumerate(sorted(paths)):
            d,rev=read(path)
            mid=d["id"]
            teams=c.execute("SELECT home_team,away_team FROM fixtures WHERE match_id=?",(mid,)).fetchone()
            if mid in clubs or not teams:raise ValueError("unbound source")
            clubs[mid]=list(teams)
            sources[mid]=rev
            samples[mid]=examples(d["frames"],913+i,size)
            print("masked",mid,len(samples[mid][0]),flush=True)
    groups=list(disjoint(clubs))
    if len(groups)<3:raise ValueError("need three disjoint club groups")
    def join(ids,k):
        return [np.concatenate(v) for v in zip(*[
            tuple(v[samples[mid][4]==k]for v in samples[mid][:4]) for mid in sorted(ids)])]
    data=dict(schema=np.array(1),buckets=BUCKETS)
    summary=dict(groups=groups,revisions=sources,matches={},metric_order=["mean","median","p90"])
    all_errors=[]
    for g,excluded in enumerate(groups):
        guard()
        index=str(g)
        included=set(clubs)-set(excluded)
        model=learn(*join(included,0),7421+g,iters)
        data["test"+index]=np.array(excluded)
        data["bound"+index]=np.zeros(len(BUCKETS),np.float32)
        data.update({"head"+index+"_"+k:v for k,v in model.items()})
        x,c,y,h=join(included,1)
        x_pred,r=predict(data,excluded[0],x,c,h)
        relative=magnitude(x_pred-y)-r
        bucket=np.searchsorted(BUCKETS,h)
        for k in range(len(BUCKETS)):
            sample=relative[bucket==k]
            if len(sample)<100:raise ValueError("insufficient validation examples")
            data["bound"+index][k]=np.quantile(sample,.90,method="higher")
        for mid in excluded:
            x,c,y,h,_=samples[mid]
            pred,r=predict(data,mid,x,c,h)
            summary["matches"][mid]=score((pred,r,c,h),y)
            all_errors.append((pred,r,c,h,y))
            print(mid,summary["matches"][mid],flush=True)
    p,r,c,h,y=[np.concatenate(v) for v in zip(*all_errors)]
    summary["pooled"]=score((p,r,c,h),y)
    bins=np.searchsorted(BUCKETS,h)
    summary["horizon"]={}
    for i,k in enumerate(BUCKETS):
        m=bins==i
        summary["horizon"][int(k)]=score((p[m],r[m],c[m],h[m]),y[m])
    print("pooled",summary["pooled"],flush=True)
    guard()
    dest=target.with_suffix(".partial")
    with dest.open("wb") as file:np.savez_compressed(file,**data)
    dest.replace(target)
    report.write_text(json.dumps(summary,indent=2),encoding="utf-8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("sources",nargs="+",type=Path)
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--model",type=Path,required=True)
    parser.add_argument("--report",type=Path,required=True)
    args=parser.parse_args()
    train(args.sources,args.model,args.report,args.db)
