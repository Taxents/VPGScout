"""Playback only. Re-evaluate the colour evidence before marker suppression."""
from collections import defaultdict
from .camera_curve import observations,smooth
from .joint_paths import holes
from .replay_motion import distance,between
from .short_motion import crossing,independent
from .trajectory import search,merge


def proof(p,k,xy):
    return any(label==k and q>=135 and best>=q and distance((x,y),xy)<1.25
               for x,y,q,_,label,best,_ in p[k-4].tolist())


def solve(k,a,b,path,occupied,peaks,cam):
    left,right=path[a],path[b]
    width=b-a
    if not 2<=width<=42 or min(left[3],right[3])<.6 or distance(left,right)>1+width*1.95:return
    if not proof(peaks[a],k,left) or not proof(peaks[b],k,right):return
    pool=defaultdict(list)
    for i in range(a+1,b):
        for x,y,q,total,label,best,other in peaks[i,k-4].tolist():
            if q<22 or q<.55*best or total<other:continue
            if any(j!=k and distance((x,y),v)<1.7 for j,v in occupied[i].items()):continue
            pool[i].append((i,x,y,q/255))
    chain=search((a,*left[:2],left[3]),(b,*right[:2],right[3]),pool,6,limit=1.05)
    if not chain:return
    reads={t:(x,y,.6+.4*q) for t,x,y,q in chain[1:-1]}
    if len(reads)<max(1,.4*(width-1)):return
    solid=[t for t,x,y,q in chain[1:-1] if q>=.52]
    if len(solid)<.2*(width-1) or any(t-s>8 for s,t in zip([a]+solid,solid+[b])):return
    xy=smooth(a,b,left,right,reads)
    for i,p in xy.items():
        if not (13<=p[0]<=210 and 10<=p[1]<=118):return
        if i in cam and cam[i][2]>=.72 and distance(p,cam[i])>1.65:return
        if i in reads and distance(p,reads[i])>1.35:return
        if i>a and distance(p,xy[i-1])>2.25:return
        for j,q in occupied[i].items():
            if j==k:continue
            if distance(p,q)<1.85:return
            if i>a and j in occupied[i-1] and crossing(xy[i-1],p,occupied[i-1][j],q):return
        if i in (a,b):continue
        if any(v[3]>=.74 and distance(v[1:3],p)>2 and distance(v[1:3],left)<1+2*(i-a)
               and distance(v[1:3],right)<1+2*(b-i) for v in pool[i]):return
    return dict(symbol=k,left=a,right=b,segment=left[2],end_segment=right[2],ticks=sorted(reads),hz=6,
                method='colour peaks',samples=[(i,xy[i]) for i in range(a+1,b)])


def propose(tr,m,live,blocked,peaks,cam):
    if (peaks.shape!=(len(live),11,6,7) or len(tr['frames'])!=len(live) or tr['fps']!=6
            or m.get('analysis_eligible') is not False):raise ValueError('Different colour timeline')
    paths,occupied,veto=observations(tr,m,blocked)
    cuts=set(m['boundaries'])
    offers=[]
    for k,path in paths.items():
        for a,_,_,b in holes(path,live,cuts):
            if a is None or b is None or any((t,k) in veto for t in range(a,b+1)):continue
            w=solve(k,a,b,path,occupied,peaks,cam.get(k,{}))
            if w:offers.append(w)
    return independent(offers,paths)


def corroborate(w,temporal):
    k=w['symbol']
    checks=[]
    for i,xy in w['samples']:
        near=[p for p in temporal[2*i+1].tolist() if p[6]==k and p[7]>=130 and distance(p,xy)<1.45]
        if len(near)==1:checks.append(i)
    if len(checks)>=max(2,.25*len(w['samples'])):return checks


def recover(tr,m,live,blocked,peaks,cam,temporal,scores):
    from .marker_witness import aligned
    if len(temporal)!=2*len(live) or 'colour_peak_windows' in m:raise ValueError('Different peak timeline')
    offers=[]
    for w in propose(tr,m,live,blocked,peaks,cam):
        if not aligned(scores,w['left'],w['right']):continue
        checks=corroborate(w,temporal)
        if checks:
            w['checks']=checks
            offers.append(w)
    start=len(m['spans'])
    kept=merge(tr,m,offers)
    for s,w in zip(m['spans'][start:],kept,strict=True):s['colour_checks']=w['checks']
    m['colour_peak_windows']=len(kept)
    return kept

