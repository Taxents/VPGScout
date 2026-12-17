"""Visual label grouping for 540p match review, scoped to one run and team."""
from collections import Counter
import json
from contextlib import closing
import cv2
import numpy as np
from .baseline import LAB, digest, save
from .review_store import Store
from .tag_evidence import crops,low_priority


def fingerprint(crop):
    # Align white strokes by their leftmost and topmost edges, remove turf.
    a = cv2.resize(crop,None,fx=.25,fy=.25,interpolation=cv2.INTER_AREA)
    bright = np.min(a,axis=2).astype(np.float32)
    strokes = np.maximum(0,bright-max(105,float(np.median(bright))+28))
    out = np.zeros((11,68),np.float32)
    width = min(strokes.shape[1],68)
    out[:,:width] = strokes[:,:width]
    out -= .8*cv2.GaussianBlur(out,(7,3),1.2)
    return out/max(1,np.linalg.norm(out))


def group_labels(images,records,threshold=.82):
    """Star clusters. Each member must directly match the exemplar."""
    if len(images)!=len(records):
        raise ValueError('image count mismatch')
    if not images:
        return []
    a = np.stack([fingerprint(c) for c in images])
    mat = a.reshape(len(a),-1)
    scores = cv2.gemm(mat,mat,1,None,0,flags=cv2.GEMM_2_T)
    for dy,dx in [(0,1),(1,0),(1,1),(1,-1)]:
        shifted = np.roll(a,(dy,dx),axis=(1,2))
        if dy:shifted[:,0]=0
        if dx:shifted[:,:,0 if dx==1 else -1]=0
        s = cv2.gemm(mat,shifted.reshape(len(a),-1),1,None,0,flags=cv2.GEMM_2_T)
        np.maximum(scores,s,out=scores)
        np.maximum(scores,s.T,out=scores)
    sides = np.array([r['side'] for r in records])
    hits = (scores>=threshold)&(sides[:,None]==sides[None,:])
    np.fill_diagonal(hits,True)
    groups = []
    while True:
        counts = hits.sum(axis=1)
        seed = int(np.argmax(counts))
        if counts[seed]<4:
            break
        ids = np.flatnonzero(hits[seed])
        hits[:,ids] = False
        hits[ids,:] = False
        ids = ids[np.argsort(-scores[seed,ids])]
        groups.append([int(i) for i in ids])
    return groups


def gallery():
    low_priority()
    info = json.loads((LAB/'pilot.json').read_text(encoding='utf8'))
    tags = json.loads((LAB/'tag-evidence.json').read_text(encoding='utf8'))
    if tags['manifest']!=digest(LAB/'pilot.json'):
        raise ValueError('Re-run tag scan')
    rows = tags['readings']
    images = []
    with closing(Store()) as store:
        stream = crops(store.observations(tags['run']),info['files'])
        for (im,key),row in zip(stream,rows,strict=True):
            if any(row[k]!=v for k,v in key.items()):
                raise ValueError('crop correspondence changed')
            images.append(im)
    groups = group_labels(images,rows)
    summary = []
    for ids in groups:
        votes = Counter(rows[i]['uid'] for i in ids if 'uid' in rows[i])
        group = [rows[i] for i in sorted(ids)]
        uid = next(iter(votes)) if len(votes)==1 and sum(votes.values())>=3 else None
        summary.append(dict(side=group[0]['side'],uid=uid,votes=dict(votes),seed=ids[0],
                            samples=[[x['period'],x['s']] for x in group]))
    data = dict(run=tags['run'],manifest=tags['manifest'],source=digest(LAB/'tag-evidence.json'),
                engine=digest(__file__),groups=summary)
    save(LAB/'tag-groups.json',data)
    print(len(groups),'groups',sum(map(len,groups)),'samples')
    for i,g in enumerate(summary[:30]):
        print(i,len(g['samples']),g['side'],g['votes'])
    # Show representative and the two weakest matches for visual audit.
    board = np.zeros((len(groups)*44,850,3),np.uint8)
    for n,ids in enumerate(groups):
        cv2.putText(board,str(n),(2,n*44+29),0,.68,(210,210,210),1)
        for j,i in enumerate((ids[0],ids[-2],ids[-1])):
            im=images[i][:,:264]
            x = 40+j*270
            board[n*44:(n+1)*44,x:x+im.shape[1]]=im
    if groups:
        cv2.imwrite(str(LAB/'tag-audit.png'),board)


if __name__=='__main__':
    gallery()
