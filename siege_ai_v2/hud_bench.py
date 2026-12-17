"""Collect paired UI scores without keeping any footage."""
import cv2
from .ball_hud import plus_score
from .contact_bench import load,PATH,save_evidence,read
from .ball_bench import stored
from .ball_data import frames
from .gpu_bench import guard


def collect():
    raw,a,b=load()
    cv2.setNumThreads(2)
    scores=[]
    total=0
    for p,half in enumerate(read('ball-detections.json')['periods'],1):
        for i,fr in frames(p,range(len(half))):
            if i%120==0:guard()
            img=cv2.resize(stored(fr),(960,540),interpolation=cv2.INTER_AREA)
            scores.append([[x,y,round(plus_score(img,x,y),4)] for x,y in sorted(
                {(x,y) for x,y,q in a[total]+b[total] if q>=.30})])
            total+=1
    save_evidence(PATH/'hud.json',scores)


if __name__=='__main__':collect()

