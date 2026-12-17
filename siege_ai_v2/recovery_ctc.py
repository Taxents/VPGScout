"""Roster-constrained CTC likelihoods for source review. No automatic attribution."""
import string
import cv2
import numpy as np
from .lobby import key
from .scouting_nameplates import plates,consensus

ALPHABET=" "+string.digits+string.ascii_lowercase


def likelihood(prob,words):
    """Sum blank-separated CTC paths. Columns zero and one are blank and digit zero."""
    if not words:
        return np.empty((len(prob),0))
    n,k=len(prob),len(words)
    length=np.array(list(map(len,words)),int)
    width=int(length.max())*2+1
    ids=np.zeros((k,width),int)
    for i,w in enumerate(words):
        ids[i,1:2*len(w):2]=[ALPHABET.index(c) for c in w]
    jump=np.zeros_like(ids,bool)
    jump[:,2:]=(ids[:,2:]!=0)&(ids[:,2:]!=ids[:,:-2])
    mass=np.zeros((n,k,width),np.float64)
    mass[:,:,0]=1.
    for values in prob.transpose(1,0,2):
        paths=mass.copy()
        paths[:,:,1:]+=mass[:,:,:-1]
        paths[:,:,2:]+=mass[:,:,:-2]*jump[:,2:]
        mass=paths*values[:,ids]
    return mass[:,np.arange(k),2*length]+mass[:,np.arange(k),2*length-1]


def probabilities(rec,pred):
    # Work in the same normalization as the exact-match table. Do not assign
    # non-Latin readings to the nearest English letter.
    ids=rec.postprocess_op.dict
    out=np.zeros((*pred.shape[:2],len(ALPHABET)),np.float32)
    out[:,:,0]=pred[:,:,0]
    for ch in "-_. ":
        if ch in ids:out[:,:,0]+=pred[:,:,ids[ch]]
    for i,ch in enumerate(ALPHABET[1:],1):
        for c in set((ch,ch.upper())):
            if c in ids:out[:,:,i]+=pred[:,:,ids[c]]
    return out


def evaluate(rec,images,table):
    words=sorted(table)
    people=np.array([table[w] for w in words],int)
    order=sorted(range(len(images)),key=lambda i:images[i].shape[1]/images[i].shape[0])
    result=[None]*len(images)
    for i in range(0,len(images),rec.rec_batch_num):
        idx=order[i:i+rec.rec_batch_num]
        ratio=max(images[j].shape[1]/images[j].shape[0] for j in idx)
        batch=np.stack([rec.resize_norm_img(images[j],ratio) for j in idx]).astype(np.float32)
        pred=rec.session(batch)[0]
        if pred.shape[2]!=len(rec.postprocess_op.character) or not np.isfinite(pred).all():
            raise ValueError("unrecognized OCR vocabulary")
        readings=rec.postprocess_op(pred)
        prob=probabilities(rec,pred)
        scores=np.log(np.maximum(likelihood(prob,words),1e-250))
        greedy=np.log(np.maximum(prob.max(axis=2),pred.max(axis=2)).clip(1e-12)).sum(1)
        for j,k in enumerate(idx):
            text,q=readings[j]
            best=scores[j].argmax()
            uid=int(people[best])
            runner=np.max(scores[j,people!=uid],initial=-600)
            result[k]=(text,float(q),uid,float(scores[j,best]-runner),
                       float(scores[j,best]-greedy[j]),len(words[best]))
    return result


def summarize(variants,table):
    """Compare roster candidates with the open recognition path and all other IDs."""
    name,score=consensus([(r[0],r[1]) for r in variants],table)
    exact=table.get(key(name)) if score>=.8 else None
    good=[r for r in variants if r[5]>=5 and r[3]>=7 and r[4]>=-5]
    ids={r[2] for r in good}
    strong={table[key(r[0])] for r in variants if r[1]>=.8 and key(r[0]) in table}
    suggestion=None
    if len(good)>=2 and len(ids|strong)==1:
        suggestion=good[0][2]
    return dict(exact=exact,q=round(score,4),candidate=suggestion,
                margin=round(min((r[3] for r in good),default=0),2),
                relative=round(min((r[4] for r in good),default=-999),2),
                conflict=len(ids|strong)>1)


def read(frames,ocr,first,table,guard):
    """Retain geometry even when the name cannot be read. Discard text and crops."""
    if not table:raise ValueError("empty fixture lexicon")
    crops=[]
    positions=[]
    for i,frame in enumerate(frames,first):
        for (x,y),crop in plates(frame):
            positions.append((i,x,y))
            crops.append(crop)
    variants=[]
    for stretch in (1,1.3,1.6):
        guard()
        wide=crops if stretch==1 else [cv2.resize(c,None,fx=stretch,fy=1,interpolation=cv2.INTER_CUBIC)
                                      for c in crops]
        variants.append(evaluate(ocr.text_recognizer,wide,table))
    return [dict(tick=t,x=x,y=y,**summarize(items,table))
            for (t,x,y),items in zip(positions,zip(*variants,strict=True),strict=True)]
