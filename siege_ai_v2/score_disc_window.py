"""Separate strong-centre agreement, wrong colours and negative controls."""
from collections import Counter
import numpy as np
from .baseline import LAB,save,digest
from .check_disc_centres import measure
from .check_star_identity import page


def read(tag,name):
    z=np.load(LAB/('window-'+tag+'.npz'))
    return np.split(z[name],z[name+'_offsets'][1:-1])


def score():
    data=page(LAB/'outlier-review.html')
    frames=data['tracking']['frames']
    results={}
    for name in ('base','window'):
        rows=read('siege',name)
        counts=Counter()
        for i in range(2850,len(rows)):
            fr=frames[i]['team']
            if len(fr)<6:continue
            peaks=[p for p in rows[i].tolist() if p[7]>=165]
            counts['steps']+=1
            counts['excess']+=max(0,len(peaks)-11)
            for k,x,y,seg,q in fr:
                if q<.85 or any((x-u)**2+(y-v)**2<36 for j,u,v,*_ in fr if j!=k):continue
                choices=[p for p in peaks if (x-p[0])**2+(y-p[1])**2<=4]
                counts['anchors']+=1
                counts['correct' if len(choices)==1 and choices[0][6]==k else 'wrong' if choices else 'missing']+=1
        counts['negative_peaks']=sum(sum(p[7]>=165 for p in r.tolist()) for r in read('empty',name))
        vill=read('vill',name)
        manual=measure(3043,[[[p[:2] for p in r.tolist() if p[2]>=160],[]] for r in vill])[::2]
        counts['independent_matches']=sum(p['matched'] for p in manual)
        counts['independent_centres']=sum(p['marked'] for p in manual)
        counts['independent_predictions']=sum(p['found'] for p in manual)
        print(name,counts)
        results[name]=counts
    save(LAB/'window-scores.json',results)


if __name__=='__main__':score()
