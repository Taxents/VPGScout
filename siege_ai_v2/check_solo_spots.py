"""Centres marked in a 3x2-column contact sheet before inspecting tracker coordinates."""
import numpy as np
from .baseline import LAB,save
from .check_solo_paths import fixture
from .solo_radar import build
from scipy.spatial.distance import cdist

# Quarter-wise median whole-second sample among frames showing all 22.
# Only count visually distinguishable centres. Some adjacent icons are ambiguous.
LABELS=[
(1637,[(60,213),(218,184),(316,167),(346,220),(420,215),(209,228),(266,318),(326,313),(415,334)],
 [(310,146),(578,217),(227,250),(284,264),(276,284),(250,300),(298,319),(356,322),(372,253),(425,247),(425,344)]),
(1879,[(754,201),(1091,106),(1074,166),(1149,227),(1105,276)],
 [(1129,82),(1124,114),(1084,130),(1165,153),(1031,187),(1136,195),(1150,206),(1187,224),(1180,231),(1280,195),(1170,317)]),
(2136,[(443,437),(411,461),(395,487),(504,489),(350,542),(435,540),(513,543),(618,575),(486,588),(462,616)],
 [(83,579),(323,550),(350,469),(430,424),(433,447),(469,459),(464,474),(422,515),(487,503),(475,521),(431,604)]),
(2304,[(812,479),(769,524),(900,510),(903,585),(871,610),(955,610),(1233,588)],
 [(855,444),(790,495),(830,493),(930,493),(874,524),(838,551),(724,566),(765,580),(896,563),(972,563),(890,649)])
]


# At the first time, a four-second pre-roll landed two samples late.
# Re-read the continuous reference at index 942. These labels follow inspection
# of the discrepancy and must be kept separate from the initial check.
REFERENCE=(1637,[(60,213),(207,182),(310,168),(342,216),(416,206),(198,229),
                 (236,276),(255,309),(313,304),(405,321),(294,262)],
           [(310,146),(575,221),(217,245),(275,260),(266,282),(239,299),
            (285,313),(344,310),(363,246),(417,240),(420,332)])


def check():
    rows,live,cuts=fixture(False)
    data=build(rows,live,cuts)
    result=[]
    for j,(at,*labels) in enumerate([*LABELS,REFERENCE]):
        row=data['frames'][(at-1480)*6]
        assert [len(g) for g in row]==[11,11]
        for side,points in enumerate(labels):
            ref=(np.array(points)-[672*(j%2),384*((j%4)//2)])/3
            measured=np.array(row[side])
            d=cdist(ref,measured[:,:2])
            pairs=[(i,k) for i,k in enumerate(d.argmin(axis=1)) if d[i,k]<=2 and d[:,k].argmin()==i]
            result.append(dict(at=at,reference_recheck=j==4,side=side,marked=len(ref),matched=len(pairs),
                estimated=sum(int(measured[k,3]==0) for i,k in pairs),
                missed=[points[i] for i in range(len(ref)) if i not in dict(pairs)],
                unmatched=[measured[k,:2].tolist() for k in range(11) if k not in dict(pairs).values()]))
    save(LAB/'solo-spots.json',result)
    for r in result:print(r)


if __name__=='__main__':check()
