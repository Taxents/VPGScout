"""Short dropouts between observed markers on one continuous colour track."""
from collections import defaultdict
from .replay_motion import distance,between
from .trajectory import merge


def crossing(a,b,p,q):
    # Minimum team separation over a whole linear playback step, in metres.
    x,y=(a[0]-p[0])*105/194,(a[1]-p[1])*68/106
    dx,dy=(b[0]-q[0])*105/194-x,(b[1]-q[1])*68/106-y
    denom=dx*dx+dy*dy
    u=min(1.,max(0.,-(x*dx+y*dy)/denom)) if denom else 0.
    return (x+u*dx)**2+(y+u*dy)**2<1.6**2


def independent(attempts,paths):
    used=defaultdict(list)
    conflict=set()
    for j,w in enumerate(attempts):
        k,a,b=w['symbol'],w['left'],w['right']
        prev=paths[k][a]
        for i,xy in w['samples']+[(b,paths[k][b])]:
            for h,p,q in used[i]:
                if crossing(prev,xy,p,q):conflict.update((j,h))
            used[i].append((j,prev,xy))
            prev=xy
    return [w for j,w in enumerate(attempts) if j not in conflict]


def flank(path,edge,step):
    """Fit a local velocity through the observed endpoint, ignoring other estimates."""
    p=path[edge]
    rows=[]
    for j in range(1,5):
        q=path.get(edge+j*step)
        if q is None or not q[3]:continue
        if q[2]!=p[2]:break
        rows.append((j*step,q))
        if len(rows)==3:break
    if not rows or abs(rows[0][0])>2 or max([p[3]]+[q[3] for _,q in rows])<.80:return
    denom=sum(abs(dt) for dt,_ in rows)
    vel=[sum((q[axis]-p[axis])*(1 if dt>0 else -1) for dt,q in rows)/denom for axis in (0,1)]
    if distance(vel,(0,0))>2.12:return
    if any(distance([p[0]+dt*vel[0],p[1]+dt*vel[1]],q)>.96 for dt,q in rows):return
    return vel,len(rows)


def proposal(k,a,b,path,occupied,cam,temporal=None):
    l,r=path[a],path[b]
    width=b-a
    if not 2<=width<=7 or l[2]!=r[2] or min(l[3],r[3])<.58:return
    if distance(l,r)>1.85*width+.55:return
    f=flank(path,a,-1)
    g=flank(path,b,1)
    # A camera marker may corroborate motion through a weak radar flank.
    checks=[]
    for i in range(a+1,b):
        if i not in cam or cam[i][2]<.72:continue
        d=distance(between(l[:2],r[:2],(i-a)/width),cam[i])
        if d>1.55:return
        if d<=1.2:checks.append(i)
    supported=len(checks)>=max(1,(width-1)*.5)
    if not supported and (not f or not g or min(f[1],g[1])<2 and width>=4):return
    if not f and not g and len(checks)<max(2,width-2):return
    if not f or not g:
        chord_velocity=[(r[d]-l[d])/width for d in (0,1)]
        f=f or (chord_velocity,0)
        g=g or (chord_velocity,0)
    mid=between(l[:2],r[:2],.5)
    forward=[l[d]+f[0][d]*width/2 for d in (0,1)]
    reverse=[r[d]-g[0][d]*width/2 for d in (0,1)]
    residual=max(distance(forward,mid),distance(reverse,mid))
    if residual>(2.25 if supported else 1.45) or distance(forward,reverse)>(3.1 if supported else 1.9):return
    # Shrink the tangent correction toward the chord for noisy flank estimates.
    pred={a:l[:2],b:r[:2]}
    for i in range(a+1,b):
        u=(i-a)/width
        chord=between(l[:2],r[:2],u)
        cubic=[l[d]+(r[d]-l[d])*u*u*(3-2*u)+width*u*(1-u)*((1-u)*f[0][d]-u*g[0][d]) for d in (0,1)]
        xy=between(chord,cubic,.35 if supported else .6)
        if temporal is not None:
            for j in (2*i,2*i+1):
                for p in temporal[j].tolist():
                    if p[7]<190 or distance(xy,p)>1.4 or p[6]==k:continue
                    other=occupied[i].get(p[6])
                    if not other or other[3]<.70 or distance(other,xy)<4:return
        if not (13<=xy[0]<=210 and 10<=xy[1]<=118):return
        if i in cam and cam[i][2]>=.72 and distance(xy,cam[i])>1.55:return
        pred[i]=xy
    for i in range(a,b+1):
        for other,pos in occupied[i].items():
            if other==k:continue
            if distance(pred[i],pos)<1.9:return
            if i>a and other in occupied[i-1]:
                if crossing(pred[i-1],pred[i],occupied[i-1][other],pos):return
    ticks=[]
    if temporal is not None:
        # A camera sighting in the middle cannot prove the identity of the
        # outgoing player. Challenge both flanks with unused colour evidence.
        for edge,step in ((a,-1),(b,1)):
            votes=0
            for i in (edge,edge+step,edge+2*step):
                if i not in path or path[i][2]!=l[2] or not path[i][3]:continue
                if i in cam and cam[i][2]>=.72:
                    if distance(path[i],cam[i])>1.8:return
                    if distance(path[i],cam[i])<1.3:votes+=1
                for j in (2*i,2*i+1):
                    peaks=[p for p in temporal[j].tolist() if p[6]==k and p[7]>=190]
                    if len(peaks)!=1:continue
                    delta=distance(peaks[0],path[i])
                    if delta>2.2 and peaks[0][7]>=225:return
                    if delta<1.35:votes+=1
            if not votes:return
        for i in range(a+1,b):
            for j in (2*i,2*i+1):
                peaks=[p for p in temporal[j].tolist() if p[6]==k and p[7]>=175 and p[2]>max(p[3:6])]
                if len(peaks)==1 and distance(peaks[0],pred[i])<1.2:ticks.append(j)
        # Motion alone can follow the wrong exit from two parallel runs.
        if not checks and not ticks:return
        if width>=4 and len(set(checks)|{j//2 for j in ticks})<2:return
    return dict(symbol=k,left=a,right=b,segment=l[2],end_segment=r[2],
        ticks=ticks,hz=12,samples=[(i,pred[i]) for i in range(a+1,b)],method='two-way motion',
        camera_checks=checks,residual=round(residual,3),support=[f[1],g[1]])


def recover(tr,m,live,blocked,cam,temporal):
    n=len(tr['frames'])
    if (len(temporal)!=2*n or len(live)!=n or tr['fps']!=6 or m.get('analysis_eligible') is not False
            or 'short_windows' in m):raise ValueError('Different short timeline')
    paths=defaultdict(dict)
    occupied=defaultdict(dict)
    veto=blocked|{(int(i),p['symbol']) for i,g in m.get('marker_conflicts',{}).items() for p in g}
    cuts=set(m['boundaries'])
    for i,f in enumerate(tr['frames']):
        patches={p[0]:p for p in m.get('replacements',{}).get(i,[])}
        for p in f['team']+m['fills'].get(i,{}).get('team',[]):
            k=p[0]
            if k in occupied[i] or k in patches:veto.add((i,k))
            paths[k][i]=occupied[i][k]=patches.get(k,p)[1:]
    from .marker_witness import timing,aligned
    scores=timing(tr,[row[:,:8] for row in temporal[1::2]])
    attempts=[]
    for k,path in paths.items():
        for a,b in zip(path,list(path)[1:]):
            if not 2<=b-a<=7 or a<4 or b+4>=n:continue
            if any(not live[i] or i in cuts or (i,k) in veto for i in range(a-4,b+5)):continue
            if not aligned(scores,a,b):continue
            w=proposal(k,a,b,path,occupied,cam.get(k,{}),temporal)
            if w:attempts.append(w)
    kept=merge(tr,m,independent(attempts,paths))
    for w,s in zip(kept,m['spans'][len(m['spans'])-len(kept):],strict=True):
        s.update(camera_checks=w['camera_checks'],residual=w['residual'],support=w['support'],flank_checked=True)
    m['short_windows']=len(kept)
    return kept
