"""Visible second-half markers manually located in Noir sample 55 of the 2040s capture."""
from .check_shape_evidence import load
from .baseline import LAB,save
from .pair_shapes import classify,match
import json,numpy as np

# Marker centres read from the 2x frame crop. Do not infer hidden or touching markers.
RED=[(37,125),(216,86),(230,72),(256,97),(294,72),(315,39),(313,93),(212,151),(288,142),(319,148)]
TRI=[(318,54),(294,86),(319,78),(319,102),(285,108),(238,149),(296,157),(328,139),(412,133)]


def check():
    info=json.loads((LAB/'pair-review.json').read_text())
    w=next(w for w in info['windows'] if w['start']==2040)
    # A direct seek to 2048s showed this exact frame at the start.
    # The 2040s continuous decoder reached it at sample 55, not 48.
    output={}
    for index in (0,1,2,3):
        points=classify(load(info,w,index)[55])
        if index:points=points[::-1]
        scores=[]
        for expected,found in zip([TRI,RED],points):
            hits=match(np.array(expected)/2,found,w['shift'] if index else [0,0])
            scores.append(dict(visible=len(expected),found=len(found),matched=len(hits)))
        output[index]=scores
    print(output)
    save(LAB/'shape-spot.json',output)


if __name__=='__main__':check()
