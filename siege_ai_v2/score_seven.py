"""Compare on the held-out half, independent fixture and negative controls."""
from collections import Counter
import numpy as np
from scipy.spatial.distance import cdist
from .check_full_opponent import sections,page,LAB,supported,save
from .check_layout_reports import MINDSET,measure,load
from .pair_shapes import match


def read(name):
    a=np.load(LAB/(name+'.npz'))
    return np.split(a['points'],a['offsets'][1:-1])


def peaks(rows,threshold):
    return [r[r[:,2]>=threshold,:2].astype(float) for r in rows]


def compare(test,frames,windows):
    counts=Counter()
    for start,right in windows:
        for j in range(9,len(right)-9):
            def marks(i):
                a=right[i]
                return a[a[:,3]>=200,:2].astype(float)+[0,3]
            other=marks(j)
            if not 4<=len(other)<=11:continue
            i=start+j
            pts=test[i]
            base=np.array([p[:2] for p in frames[i][0]]).reshape(-1,2)
            missing=other[~(cdist(other,base)<=2).any(1)]
            added=pts[~(cdist(pts,base)<=2).any(1)]
            counts.update(dict(frames=1,available=len(other),detected=len(pts),
                hits=len(match(pts,other,[0,0])),missing=len(missing),extra=len(added),
                recovered=len(match(added,missing,[0,0])),delayed=len(match(added,marks(j+9),[0,0])),
                overfull=int(len(pts)>11)))
    return dict(counts)


def run():
    frames=page(LAB/'contrast-noir.html')['solo']['frames']
    windows=[(i,r) for i,l,r,s in sections() if i>=3000 and supported(s)]
    base,fade,_,_,start=load(1654168)
    report={}
    for name,noir,mind,empty,limits in [
        ('primary',read('solo-stream'),base,read('transparent-empty-old'),[145]),
        ('fade',read('fade-stream'),fade,read('transparent-empty-new'),[155]),
        ('seven',read('seven-noir'),read('seven-mindset'),read('seven-empty'),[100,145,155,175,200,220,235])]:
        for q in limits:
            results=compare(peaks(noir,q),frames,windows)
            labels=measure(start,[[p,[]] for p in peaks(mind,q)],MINDSET)
            results['mindset']=sum(r['matched'] for r in labels if r['side']==0)
            results['mindset_detections']=sum(r['found'] for r in labels if r['side']==0)
            results['outside']=sum(map(len,peaks(empty,q)))
            report[name+str(q)]=results
            print(name,q,results)
    save(LAB/'seven-scores.json',report)


if __name__=='__main__':run()
