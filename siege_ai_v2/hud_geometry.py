"""Locate both observed Clubs HUD layouts using the two goal lines outside the pitch."""
import cv2
import numpy as np


def strip(frame):
    h,w=frame.shape[:2]
    region=frame[round(h*470/720):round(h*710/720),round(w*528/1280):round(w*752/1280)]
    return cv2.resize(region,(224,240),interpolation=cv2.INTER_AREA)


def landmarks(im):
    if im.shape!=(240,224,3):raise ValueError('Expected a 224 by 240 radar search area')
    gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY).astype(np.int16)
    def line(x,y):
        part=gray[y-10:y+10]
        # Ignore field texture and require a highlight along most of the goal.
        residual=2*part[:,x]-part[:,x-3]-part[:,x+3]
        return int(np.sort(residual)[5])
    return (line(9,160),line(212,160),line(19,106),line(202,106))


def classify(scores):
    """Compare two-sided goal support across five samples. 0 means no reliable layout."""
    s=np.asarray(scores,dtype=np.float32).reshape(-1,2,2)
    if not len(s):return []
    support=s.min(axis=2)
    score=np.where(support>=5,np.minimum(support,32),0)
    padded=np.pad(score,((2,2),(0,0)))
    mass=sum(padded[i:i+len(s)]*weight for i,weight in enumerate([1,2,4,2,1]))
    other=mass.min(axis=1)
    best=mass.max(axis=1)
    good=(best>=34)&(best>=other*1.6+10)
    return np.where(good,mass.argmax(axis=1)+1,0).tolist()


def normalize(im,mode):
    if mode==1:return im[96:224]
    if mode!=2:raise ValueError('Unknown HUD alignment')
    # Map original goal centres (19,106) and (202,106) to (9,64) and (212,64).
    s=203/183
    return cv2.warpAffine(im,np.float32([[s,0,9-19*s],[0,s,64-106*s]]),(224,128),
                          flags=cv2.INTER_LINEAR)

