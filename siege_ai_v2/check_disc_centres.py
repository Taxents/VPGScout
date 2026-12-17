"""Hand-labelled crops before looking at detector coordinates. Omit inseparable centres."""
from .baseline import LAB,save
from scipy.spatial.distance import cdist
from scipy.optimize import linear_sum_assignment
import numpy as np
from .solo_radar import build

# Pixel centres on a threefold zoom of the two by two evidence sheets.
REF=[
 (3057,672,384,[(1298,587),(1184,529),(1106,540),(1080,546),(1032,570),(981,571),(1001,620),(1129,579),(1126,595),(1137,622),(1075,641)],
  [(721,591),(879,560),(961,549),(975,599),(921,633),(1022,630),(1082,651),(1110,604),(1112,579),(1130,550),(1104,499)]),
 (3700,0,0,[(43,203),(255,142),(237,167),(263,192),(265,204),(240,243),(274,257),(304,171),(303,213),(330,222),(372,192)],
  [(265,115),(250,162),(254,185),(252,214),(283,160),(280,287),(328,186),(357,183),(363,243),(398,199),(606,208)]),
 (3703,0,384,[(43,577),(166,483),(218,489),(273,464),(313,501),(270,554),(312,547),(178,554),(179,603),(240,636)],
  [(196,469),(228,451),(257,471),(336,471),(293,512),(367,531),(193,545),(254,569),(349,596),(215,619),(606,593)]),
 (3701.5,672,0,[(715,192),(914,90),(947,135),(1007,150),(883,185),(880,244),(956,175),(989,190)],
  [(895,129),(892,155),(928,211),(895,269),(982,164),(1028,133),(1069,172),(1037,249),(1278,209)])]


def source():
    a=np.load(LAB/'disc-holdout.npz')
    return {k:np.split(a[k],a[k+'_offsets'][1:-1]) for k in ('classic','tri','disc','synth','fade')},a['live'].tolist(),a['cuts'].tolist(),int(a['start'])


def measure(start,frames,references=REF):
    out=[]
    for at,x,y,*groups in references:
        i=round((at-start)*6)
        for side,labels in enumerate(groups):
            expected=(np.array(labels)-[x,y])/3
            pts=np.array([p[:2] for p in frames[i][side]])
            hits=[]
            if len(pts):
                d=cdist(expected,pts)
                a,b=linear_sum_assignment(np.where(d<=2,d,100))
                hits=[(int(u),int(v)) for u,v in zip(a,b) if d[u,v]<=2]
            out.append(dict(at=at,side=side,marked=len(labels),found=len(pts),matched=len(hits),
                            missed=[i for i in range(len(labels)) if i not in dict(hits)]))
    return out


if __name__=='__main__':
    rows,live,cuts,start=source()
    for name,r in rows.items():
        groups=[[[p[:2].tolist() for p in row if p[c]>=160] for c in (2,3)] for row in r]
        s=measure(start,groups)
        print(name,[(a['matched'],a['found']) for a in s])
        out=build(r,live,cuts)
        if out:print('tracked',out['median'],out['both_eight'],[(a['matched'],a['found']) for a in measure(start,out['frames'])])

