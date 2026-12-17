"""Distinguish a small ball from the plus sign next to an overhead indicator."""
from functools import lru_cache
from pathlib import Path
import cv2,numpy as np

TEMPLATE_PATH=Path(__file__).with_name('models')/'camera-hud-v1.npy'


def plus_score(frame,x,y):
    if x<16 or y<8 or x+9>frame.shape[1] or y+9>frame.shape[0]:return 0.
    gray=cv2.cvtColor(frame[y-8:y+9,x-16:x+9],cv2.COLOR_BGR2GRAY).astype(np.float32)
    template=_template()
    # Both shapes must match at the same translation. An isolated ball or
    # white boot often matches the cross by itself, even at a high score.
    joint=cv2.matchTemplate(gray,template,cv2.TM_CCOEFF_NORMED)
    marker=cv2.matchTemplate(gray[:,:16],template[:,:10],cv2.TM_CCOEFF_NORMED)
    return float(cv2.minMaxLoc(np.minimum(joint,marker+.23))[1])


@lru_cache(maxsize=1)
def _template():
    return np.load(TEMPLATE_PATH,allow_pickle=False)


def filter_peaks(frame,row):
    return [p for p in row if p[-1]<.30 or plus_score(frame,*p[:2])<.82]
