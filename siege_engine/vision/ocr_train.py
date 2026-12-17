"""Train an isolated OCR candidate and measure domain transfer by whole fixture."""
import argparse
from collections import Counter
import io
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch.nn import functional as F
from siege_ai_v2.gpu_bench import guard
from .ocr_gpu import ALPHABET, Reader, greedy, tokenize
from .ocr_corpus import HELD
from .trt_runtime import replace_bytes, weights

def pairs(directory):
    for path in sorted(directory.glob("*.npz")):
        with np.load(path,allow_pickle=False) as data:
            for i, (img, names, confidence) in enumerate(zip(
                    data["images"],data["names"],data["confidence"],strict=True)):
                accepted = Counter(str(t) for t,q in zip(names,confidence,strict=True)
                                   if q >= .63 and 4 <= len(t) <= 16 and not t.isdigit())
                if accepted:
                    name, count = accepted.most_common(1)[0]
                    if count >= 2:
                        yield path.stem, i, img, name


def distance(a,b):
    v = list(range(len(b)+1))
    for i,x in enumerate(a,1):
        w = [i]
        for j,y in enumerate(b,1):
            w.append(min(w[-1]+1,v[j]+1,v[j-1]+int(x != y)))
        v = w
    return v[-1]


def tensor(images):
    return torch.as_tensor(np.asarray(images),device="cuda",dtype=torch.uint8)[:,None]


def normalize(batch):
    return (235 - batch.float())/120.0


@torch.inference_mode()
def measure(net, images, labels):
    net.eval()
    if not len(labels):
        return {}
    pred = [s for group in images.split(128) for s,_ in greedy(net(normalize(group)))]
    change = sum(distance(a,b) for a,b in zip(pred,labels,strict=True))
    rate = change / sum(len(a) for a in labels)
    exact = sum(a == b for a,b in zip(pred,labels,strict=True))
    return dict(n=len(labels), exact=exact, cer=round(rate,5))


def train(synthetic, public, *, out, steps=4500, batch=128, seed=3672):
    if out.exists():
        raise FileExistsError(out)
    guard()
    torch.set_num_threads(2)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    rng = np.random.default_rng(seed)
    with np.load(synthetic,allow_pickle=False) as d:
        raw = d["images"]
        targets = d["labels"].tolist()
    split = len(raw) - min(768,len(raw)//10)
    test_x = tensor(raw[split:])
    test_y = targets[split:]
    weak = list(pairs(public))
    train_real = [(im,name) for mid,i,im,name in weak if mid not in HELD]
    other = [(im,name) for mid,i,im,name in weak if mid in HELD]
    public_x = tensor([im for im,name in other]) if other else None
    public_y = [name for im,name in other]
    print("synthetic",split,"weak",len(train_real),"weak evaluation",len(other),
          "held out",HELD,flush=True)
    data = tensor(np.concatenate([raw[:split],np.array([im for im,name in train_real])])
                  if train_real else raw[:split])
    seqs = [tokenize(k) for k in targets[:split]+[name for im,name in train_real]]
    lengths = torch.tensor([len(row) for row in seqs], dtype=torch.long)
    encoded = torch.tensor([row+[0]*(16-len(row)) for row in seqs],
                           dtype=torch.long, device="cuda")
    net = Reader().cuda()
    opt = torch.optim.AdamW(net.parameters(), lr=.0025, weight_decay=.003, fused=True)
    schedule = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=.0025, total_steps=steps, pct_start=.09)
    log = []
    start = check = time.monotonic()
    size = torch.full((batch,), 32, dtype=torch.long)
    for step in range(1,steps+1):
        if time.monotonic() >= check:
            guard()
            check = time.monotonic()+1
        net.train()
        samples = rng.integers(0,split,batch)
        if train_real and step > steps * .45:
            samples[:batch//12] = rng.integers(split,len(seqs),batch//12)
        indices = torch.from_numpy(samples)
        loc = indices.cuda()
        x = normalize(data[loc])
        gain = torch.rand(batch,1,1,1,device=x.device)*.38+.81
        x = x * gain + torch.randn_like(x)*.025
        opt.zero_grad(set_to_none=True)
        with torch.autocast(device_type="cuda",dtype=torch.bfloat16):
            raw_out = net(x)
        prob = raw_out.float().log_softmax(2).transpose(0,1)
        loss = F.ctc_loss(prob,encoded[loc],size,lengths[indices],blank=0,zero_infinity=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(),3.)
        opt.step()
        schedule.step()
        if step % 300 == 0 or step in (1,steps):
            status = dict(step=step, loss=round(float(loss.detach()),4),
                          synthetic=measure(net,test_x,test_y),
                          teacher_agreement=measure(net,public_x,public_y),
                          seconds=round(time.monotonic()-start,1))
            print(status, flush=True)
            log.append(status)
            if not np.isfinite(status["loss"]):
                raise ValueError("Nonfinite CTC loss")
            if step >= 300 or step == steps:
                blob = io.BytesIO()
                torch.save(dict(version=1, alphabet=ALPHABET, state=net.state_dict(),
                                seed=seed, step=step, released=False),blob)
                replace_bytes(out,blob.getvalue())
                replace_bytes(out.with_suffix(".json"), json.dumps(dict(
                    heldout=HELD, training_sources=sorted({m for m,*_ in weak if m not in HELD}),
                    weak_labels=len(train_real), synthetic=split,
                    independent_validation=False,log=log),indent=2).encode())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--synthetic",type=Path,required=True)
    cli.add_argument("--public", type=Path,required=True)
    cli.add_argument("--steps",type=int,default=4500)
    cli.add_argument("--out",type=Path,default=weights("ocr"))
    args = cli.parse_args()
    train(args.synthetic,args.public,steps=args.steps,out=args.out)
