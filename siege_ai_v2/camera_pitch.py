"""Learn the broadcast aspect ratio from paired camera feet and radar symbols."""
from collections import defaultdict
from itertools import combinations
from statistics import median
import math


def rectify(x,y,lens):
    z=1+lens*(y-270)
    return (x-480)/z,(y-270)/z


def aligned(data):
    tr=data['tracking']
    blocked={(i,w['symbol']) for w in data.get('disputed_tracks',[]) for i in range(w['first'],w['last']+1)}
    rows=defaultdict(list)
    for path in data.get('camera_tracks',[]):
        k=path['symbol']
        for i,x,y,h,q in path['reads']:
            if (i,k) in blocked or q<.65:continue
            dots=[p for p in tr['frames'][i]['team'] if p[0]==k and p[4]>=.82]
            if len(dots)==1:rows[i].append((x,y,*dots[0][1:3],k))
    return {i:r for i,r in rows.items() if len(set(p[-1] for p in r))==len(r)}


def calibration(data,rows):
    fit=data.get('projection',{}).get('fit')
    if not fit:return
    lens=fit['lens']
    ratios=[]
    scales=[]
    for i,points in rows.items():
        if i>fit['last'] or len(points)<5:continue
        obs=[(*rectify(x,y,lens),u,v) for x,y,u,v,_ in points]
        def slope(d,spread):
            values=[(a[d+2]-b[d+2])/(a[d]-b[d]) for a,b in combinations(obs,2) if abs(a[d]-b[d])>=spread]
            if len(values)>=3:return median(values)
        sx,sy=slope(0,100),slope(1,55)
        if sx and sy and .035<sx<.3 and .035<sy<.38:
            ratios.append(sx/sy)
            scales.append(sx)
    if len(scales)<12:return
    ratio=median(ratios)
    if not .25<ratio<1.2 or median(abs(r-ratio) for r in ratios)>.08*ratio:return
    return dict(lens=lens,ratio=ratio,scale=median(scales),samples=len(scales),last=fit['last'])


def transform(points,model):
    """Fit pan and zoom using a shared scale across both rectified axes."""
    if len(points)<2 or not model:return
    ratio,lens=model['ratio'],model['lens']
    obs=[(*rectify(x,y,lens),u,v) for x,y,u,v,_ in points]
    slopes=[]
    for a,b in combinations(obs,2):
        dx,dy=a[0]-b[0],(a[1]-b[1])/ratio
        norm=dx*dx+dy*dy
        if norm>=100**2:slopes.append(((a[2]-b[2])*dx+(a[3]-b[3])*dy)/norm)
    if not slopes:return
    s=median(slopes)
    if not .78*model['scale']<=s<=1.22*model['scale']:return
    shifts=[(u-x*s,v-y*s/ratio) for x,y,u,v in obs]
    ox,oy=map(median,zip(*shifts))
    if max(math.dist(z,(ox,oy)) for z in shifts)>2.7:return

    def project(x,y):
        a,b=rectify(x,y,lens)
        u,v=a*s+ox,b*s/ratio+oy
        if not (14<=u<=208 and 11<=v<=117):return
        if min(math.dist((u,v),q[2:4]) for q in obs)>42:return
        return u,v
    return project

