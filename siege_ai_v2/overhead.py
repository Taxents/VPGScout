"""Link camera contacts to provisional radar segments using the in-game colour marker.
No OCR, user handles or assumptions about the nearest radar marker.
"""
from collections import Counter
import math
import cv2,numpy as np
from .classic_radar import LABELS

# Expected BGR at the core of compressed markers in a 960 x 540 camera view.
# The same colour vocabulary as the radar with a separate white opponent class.
COLORS=np.array([[226,230,224],[176,211,45],[57,228,228],[29,107,136],
    [151,166,156],[46,160,231],[111,43,207],[135,213,42],[196,40,182],
    [152,104,101],[212,191,111],[158,208,198]],np.float32)
KEYS=(1,*range(4,len(LABELS)))
OUTLINE=np.array([
    [0,0,0,0,0,0,0,0,0],
    [0,-1,-1,-1,-1,-1,-1,-1,0],
    [0,-1,1,2,2,2,1,-1,0],
    [0,0,-1,2,2,2,-1,0,0],
    [0,0,-1,1,2,1,-1,0,0],
    [0,0,0,-1,1,-1,0,0,0],
    [0,0,0,-1,-1,-1,0,0,0],
    [0,0,0,0,-1,0,0,0,0],
    [0,0,0,0,0,0,0,0,0]],np.float32)
TEMPLATES=[cv2.GaussianBlur(np.where(OUTLINE>0,OUTLINE*weight,OUTLINE),(3,3),.52)
           for weight in (1.,.04)]


def marker(image,x,y,h):
    """Match one triangle above a visible body and reject competing peaks."""
    if not 14<=h<=90:return None
    x,y=round(x),round(y-h)
    left=max(0,x-13)
    top=max(0,y-26)
    patch=image[top:max(0,y+2),left:x+14]
    if min(patch.shape[:2])<9:return None
    gray=cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY).astype(np.float32)
    scores=np.maximum.reduce([cv2.matchTemplate(gray,t,cv2.TM_CCOEFF_NORMED) for t in TEMPLATES])
    _,score,_,(u,v)=cv2.minMaxLoc(scores)
    if score<.62:return None
    scores[max(v-3,0):v+4,max(u-3,0):u+4]=0
    if scores.max()>max(.56,score-.12):return None
    piece=patch[v:v+9,u:u+9]
    core=piece[OUTLINE==2]
    rgb=np.median(core,axis=0)
    if np.max(np.std(core,axis=0))>48:return None
    errors=np.linalg.norm(COLORS-rgb,axis=1)
    best,second=np.argsort(errors)[:2]
    if errors[best]>49 or errors[second]-errors[best]<10:return None
    return [KEYS[best],round(score,3),left+u+4,top+v+3]


def observations(store,detail,side,progress=None):
    """Read only observed team contacts, typically a small fraction of a game."""
    points=detail['contact_points']
    if not len(store)==len(points)==len(detail['contacts']):raise ValueError('Contact timeline mismatch')
    found=[]
    if 'body_marks' in detail:
        for i,team,k,q,x,y,h,u,v in detail['body_marks']:
            if team==('HOME','AWAY')[side]==detail['contacts'][i] and points[i]==[x,y,h]:
                found.append([i,k,q,u,v])
        return found
    count=0
    for i,(pt,team) in enumerate(zip(points,detail['contacts'])):
        if not pt or team!=('HOME','AWAY')[side]:continue
        if progress and count%80==0:progress()
        count+=1
        frame=cv2.resize(store[i],(960,540),interpolation=cv2.INTER_AREA)
        mark=marker(frame,*pt)
        if mark and mark[0]>=4:found.append([i,*mark])
    return found


def anchor(frames,i,k,fps,cuts):
    """Resolve a visible dot or support a covered one without filling missing locations."""
    def dot(j):
        hits=[p for p in frames[j]['team'] if p[0]==k and p[4]>=.82]
        return hits[0] if len(hits)==1 else None
    ball=frames[i].get('ball')
    hit=dot(i)
    if hit:
        if ball and math.dist(ball,hit[1:3])>10:return None
        return (i,hit,'visible')
    # A ball often hides its owner's dot. Check the same colour immediately
    # before/after, never the nearest different marker. Stop at a shot break.
    near=[]
    for sign in (-1,1):
        for step in range(1,math.floor(fps*.52)+1):
            j=i+sign*step
            if j<0 or j>=len(frames) or (j if sign>0 else j+1) in cuts:break
            point=dot(j)
            if point:
                near.append((j,point))
                break
    if not near or len({p[3] for _,p in near})>1:return None
    if ball and any(math.dist(ball,p[1:3])>5+18*abs(j-i)/fps for j,p in near):return None
    if not ball and len(near)<2:return None
    j,point=min(near,key=lambda pair:abs(pair[0]-i))
    return (j,point,'bracketed' if len(near)==2 else 'nearby')


def link(tracking,marks,cuts):
    """Consecutive matching colours on one visible segment. Never assign a VPG ID here."""
    if not tracking:return []
    fps=tracking['fps']
    frames=tracking['frames']
    cuts=set(cuts)
    slots=Counter(s.get('symbol') for s in tracking['slots'])
    segments=[]
    current=None
    last=-1
    for i,k,q,x,y in marks:
        if not last<i<len(frames):raise ValueError('Duplicate or unordered marker')
        boundary=any(j in cuts for j in range(last+1,i+1))
        gap=(i-last)/fps
        last=i
        hit=anchor(frames,i,k,fps,cuts)
        if not hit or slots[k]!=1 or q<.65:
            current=None
            continue
        at,(_,u,v,seg,_),kind=hit
        if (not current or boundary or gap>.36 or current['segment']!=seg or current['symbol']!=k or
                math.dist((u,v),current['last'])>2+abs(at-current['anchors'][-1][0])*21/fps):
            current=dict(symbol=k,segment=seg,start=i,reads=[],last=None,anchors=[])
            segments.append(current)
        current['reads'].append([i,q,x,y])
        current['anchors'].append([at,kind])
        current.update(end=i,last=(u,v))
    out=[]
    for candidate in segments:
        candidate.pop('last')
        types={kind for _,kind in candidate['anchors']}
        if types=={'visible'}:candidate['basis']='Visible'
        elif 'nearby' not in types:candidate['basis']='Bracketed'
        else:candidate['basis']='Nearby'
        if candidate['basis']!='Visible' and len(candidate['reads'])<3:continue
        if len(candidate['reads'])>=max(2,math.ceil(fps*.32)) and any(p[1]>=.75 for p in candidate['reads']):
            out.append(candidate)
    return out


def camera_only(marks,windows,cuts,fps):
    """Repeated camera colour without a matching radar segment. No position or name."""
    used={p[0] for w in windows for p in w['reads']}
    cuts=set(cuts)
    out=[]
    current=None
    for i,k,q,x,y in marks:
        if q<.65 or i in used:
            current=None
            continue
        if (not current or current['symbol']!=k or (i-current['end'])/fps>.36
                or any(j in cuts for j in range(current['end']+1,i+1))):
            current=dict(symbol=k,start=i,reads=[])
            out.append(current)
        current['reads'].append([i,q,x,y])
        current['end']=i
    return [w for w in out if len(w['reads'])>=max(3,math.ceil(.45*fps))
            and sum(p[1]>=.75 for p in w['reads'])>=2]
