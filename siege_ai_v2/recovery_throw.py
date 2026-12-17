"""Recognise a near-side throw using the waiting body and retreating ball.

A linesperson can stand on this line for a long time. A white shirt or
indicator can look like a ball. Require a coherent launch into the field
which starts over the *same* body, including detections between output ticks.
The only fixed coordinate for a throw is its touchline. It isn't a corner.
"""
import math
import numpy as np
from .recovery_launch import collect,fit
from .recovery_routes import camera,encode
from .recovery_air import rays
from .scouting_actions import DIRECT,xy,position
from collections import Counter


def at_line(f,t,model,box):
    if not f["live"] or f.get("review_phase") or f.get("stop"):return
    x,y,h,q=box
    if not (160<x<810 and 448<y<529 and 23<h<65 and .5<=q<=1.):return
    cam=camera(f,model)
    if not cam:return
    X,Y=cam.ground((x,y))
    if not (2.8<X<102.2 and 67.55<Y<73.6):return
    return (t,float(X),float(Y),*box)


def holds(fs,rows,model):
    """Trace a body backward from the release. Reject lateral runs."""
    near={}
    for t,f in enumerate(fs):
        if not (f["live"] and f.get("camera_pose")):continue
        feet=[p for box in rows[5*t+2-t%2][3]
              if (p:=at_line(f,t,model,box[:4])) is not None]
        if feet:near[t]=feet
    seen=set()
    for b in sorted(near,reverse=True):
        for p in near[b]:
            if (b,int(p[1])) in seen:continue
            track=[]
            for t in range(b,max(-1,b-90),-1):
                if t<b and (fs[t+1].get("cut") or not fs[t]["live"] or t<track[-1][0]-4):break
                center=track[-1][1] if track else p[1]
                close=[v for v in near.get(t,()) if abs(v[1]-p[1])<2.8 and abs(v[1]-center)<1.6]
                if not close:continue
                best=max(close,key=lambda v:v[-1]+.004*v[4]-.2*abs(p[1]-v[1]))
                track.append(best)
            if len(track)<8 or track[-1][0]>b-7 or np.std([v[1] for v in track])>1.05:continue
            seen.update((v[0],int(v[1])+off) for v in track for off in (-1,0,1))
            yield [[v[0],*v[3:]] for v in reversed(track)]


def population(rows,t):
    return sum(69<y<474 and q>.61 for x,y,h,q,*_ in rows[5*t+2-t%2][3])


def last_dissolve(counts,start,end):
    """Superimposed positions in an FC fade briefly double the visible cast."""
    for t in range(end-5,start-1,-1):
        before=np.median([counts[u] for u in range(t-4,t-1)])
        after=np.median([counts[u] for u in range(t+2,t+5)])
        if (counts[t]>1.25*max(before,after) and counts[t]>1.35*min(before,after)
                and counts[t]>min(before,after)+5):
            return t+1
    return start


def proofs(fs,rows,model,peaks):
    for track in holds(fs,rows,model):
        a,b=track[0][0],track[-1][0]
        if not any(f["ball"][2]==7 or xy(f["ball"])[1]<60 for f in fs[a:b+1]):continue
        if any(f.get("review_phase") or f.get("stop") for f in fs[a:b+1]):continue
        view=collect(fs,rows,model,peaks,max(a,b-14),min(b+19,len(fs)-1))
        if view and view["pixels"]:
            counts=[population(rows,t) for t in range(max(a-4,0),min(len(fs),b+9))]
            exit_rows=[[[x,y,h,q] for x,y,h,q,*_ in rows[5*t+2-t%2][3]
                        if 362<y<524 and 19<h<67 and q>=.54]
                       for t in range(view["first"],view["last"]+1)]
            yield dict(kind="throw_in",first=a,last=b,line=track,view=view,counts=counts,exit=exit_rows)


def discharges(view,hold):
    """Require one linear departure in ground projection over three ticks.

    Near the bottom of the picture, errors in the ground plane can exceed
    two metres. The hand pixel relative to the body is a stronger constraint
    than a fitted vertical coordinate. Check the original frames as well.
    """
    from collections import defaultdict
    data=rays(view)
    points=defaultdict(list)
    for p in data:
        if p[3]>=.57:points[int(p[0])].append(p)
    anchor=np.median([v[1] for v in hold])
    seen=set()
    for k in sorted(points):
        if k%5:continue
        t=view["first"]+k//5-1
        if t<hold[0][0]+7 or t>hold[-1][0]+8:continue
        for p in points[k]:
            if (p[3]<.72 or p[2]<376 or p[2]>470 or
                    abs(p[5]-anchor)>5.5 or not 57.5<p[6]<69.):continue
            for q in points[k+5]:
                if not 7<p[2]-q[2]<64 or abs(p[1]-q[1])>102:continue
                for r in points[k+10]:
                    if r[3]<.68 or not 6<q[2]-r[2]<62:continue
                    if math.hypot(*(p[1:3]-2*q[1:3]+r[1:3]))>36:continue
                    # At subframe scale the image path is better determined
                    # than the depth. Reject jumps between unrelated peaks.
                    hits=sum(any(math.dist(v[1:3],start[1:3]+(end[1:3]-start[1:3])*j/5)<10
                                 for v in points[i+j])
                             for i,start,end in ((k,p,q),(k+5,q,r)) for j in range(1,5))
                    if hits<5:continue
                    pts=np.array([v[5:7]+v[7:9]*2.05 for v in (p,q,r)])
                    a,d=np.diff(pts,axis=0)
                    if (not 1.25<np.linalg.norm(a)<6.4 or not 1.1<np.linalg.norm(d)<6.4 or
                            a[1]>-.45 or d[1]>-.35 or np.linalg.norm(d-a)>2.35):continue
                    # Match the shot back to the hands, using the observed
                    # line bias for this view. A ground-plane fit at the far
                    # end of the field need not be exact here.
                    prior=[v for v in hold if v[0]<=t]
                    if len(prior)<8 or len(prior)<.6*(t-prior[0][0]+1):continue
                    if prior[-1][0]<t-8:continue
                    X,Y=np.median([v[1:3] for v in prior[-8:]],axis=0)
                    if not 68.2<Y<73.5:continue
                    shift=np.array([X,Y])-pts[0]
                    frac=float(np.clip(-(shift@a)/(a@a),.08,1.42))
                    if np.linalg.norm(shift+frac*a)>1.95:continue
                    v=prior[-1]
                    palm=p[1:3]-(q[1:3]-p[1:3])*frac
                    if abs(palm[0]-v[3])>57 or not 10<v[4]-palm[1]<83:continue
                    if t in seen:continue
                    seen.add(t)
                    yield t,(float(X),68.),prior,pts,frac,hits


def return_to_play(fs,proof,release,origin,held):
    """Follow a visible thrower back onto the pitch to a unique known track.

    An anonymous slot can be missing while the body is outside the ground
    bounds. Follow the feet independently and only then look for the slot.
    No credit or name is inferred from this connection.
    """
    from .recovery_estimate import point,swept
    from .recovery_restart import consecutive
    view=proof["view"]
    first=min(held)
    if not any(point(fs[t],j)[3]==7 for t in held for j in range(22)):return
    if len(proof["exit"])!=view["last"]-view["first"]+1:return
    path={release:np.array(origin)}
    matched=Counter()
    for t in range(release+1,view["last"]+1):
        f=fs[t]
        if not f["live"] or f.get("cut") or f.get("stop") or f.get("review_phase"):break
        cam=camera(f,view)
        if not cam or cam.sigma>2.12:break
        options=[]
        for x,y,h,q in proof["exit"][t-view["first"]]:
            if not (362<y<524 and 19<h<67 and .54<=q<=1.):continue
            u,v=cam.ground((x,y))
            if not 63.5<v<73.6:continue
            p=np.array([u,min(v,68.3)])
            if math.dist(p,path[t-1])>1.82:continue
            if t>release+1 and np.linalg.norm(p-2*path[t-1]+path[t-2])>1.51:continue
            if v>69.7 and t>release+12:continue
            options.append((q,p))
        if not options:break
        q,p=max(options,key=lambda e:e[0])
        if any(math.dist(p,x)>1.05 and v>=q-.16 for v,x in options):break
        path[t]=p
        if t<release+3:continue
        near=sorted((math.dist(position(f,j),p),j)for j in range(22) if point(f,j)[3] in DIRECT)
        if not near or near[0][0]>1. or len(near)>1 and near[1][0]<1.95:continue
        j=near[0][1]
        if j in f.get("track_dispute",()):break
        matched[j]+=1
        if matched[j]<3:continue
        if len(matched)!=1 or not consecutive(fs,first,t):return
        missing=[k for k in range(first,release+1) if point(fs[k],j)[3]==7]
        if len(missing)<8 or release-missing[-1]>4:return
        a=min(missing)
        end=next((k for k in range(release+1,t+1) if point(fs[k],j)[3] in DIRECT),None)
        if (a<1 or end is None or any(point(fs[k],j)[3] in DIRECT or fs[k].get("reset_flow") or
                fs[k].get("placement_prior") or j in fs[k].get("track_dispute",()) for k in range(a-1,end))):return
        values=np.array([xy(held[k]) if k<=release else path[k] for k in range(a,end)])
        left=position(fs[a-1],j)
        if math.dist(left,values[0])>5.4:return
        right=position(fs[end],j)
        for k in range(min(3,len(values))):
            values[k]=np.asarray(left)+(values[k]-left)*(k+1)/4.
        if np.max(np.linalg.norm(np.diff(np.vstack((left,values,right)),axis=0),axis=1))>2.83:return
        if not swept(fs,a,j,values):return
        return dict(first=a,last=end-1,slot=j,confirmed=t,coordinates=[encode(p) for p in values])


def plan(fs,proof):
    from .recovery_restart import consecutive,place
    a,b=proof["first"],proof["last"]
    view=proof["view"]
    if (view["first"]!=max(a,b-14) or view["last"]!=min(b+19,len(fs)-1)
            or not .0002<view["lens"]<.004 or not .2<view["ratio"]<.85 or b-a>90
            or not consecutive(fs,a,b) or not 8<=len(proof["line"])<=90):return
    hold=[]
    for t,*box in proof["line"]:
        if t<a or t>b or hold and not 0<t-hold[-1][0]<=4:return
        v=at_line(fs[t],t,view,box)
        if v is None or hold and abs(v[1]-hold[-1][1])>=1.6:return
        hold.append(v)
    if hold[0][0]!=a or hold[-1][0]!=b or np.std([v[1] for v in hold])>1.05:return
    counts=dict(enumerate(proof["counts"],max(0,a-4)))
    if len(counts)!=min(len(fs),b+9)-max(0,a-4):return
    for t,origin,prior,pts,frac,hits in discharges(view,hold):
        if not consecutive(fs,a,t+3) or any(f.get("review_phase") for f in fs[a:t+1]):continue
        first=max(a,last_dissolve(counts,max(a,4),t))
        prior=[v for v in prior if v[0]>=first]
        if len(prior)<8:continue
        first=prior[0][0]
        amount=sum(f["ball"][2]==7 or math.dist(xy(f["ball"]),origin)>4 for f in fs[first:t+1])
        if amount<3:continue
        # A retained flight must clear the same camera and HUD checks as
        # the corners. The launch alone cannot establish the height.
        arc=fit(fs,view,t,origin,pts,frac,z0=2.05)
        if arc:
            tail={t+i//5:xy(p) for i,p in enumerate(arc["xyz"]) if i%5==0}
        else:
            tail={}
            for u in range(1,min(9,len(fs)-t)):
                p=fs[t+u]["ball"]
                if p[2] not in DIRECT or not consecutive(fs,t,t+u):continue
                end=np.asarray(xy(p))
                move=end-origin
                expected=(pts[2]-pts[0])*.5
                dist=np.linalg.norm(move)
                if (move[1]>-.7 or not .7*u<dist<6.4*u or
                    np.dot(expected,move)<.78*np.linalg.norm(expected)*dist):continue
                tail={t+j:(np.array(origin)+move*j/u).tolist() for j in range(1,u)}
                break
            else:continue
        r=place(fs,first,t,origin,"throw_in",len(prior),tail)
        if not r:continue
        # A player can take short steps along the line before throwing.
        # Move the held ball only while that same body is actually seen.
        start=r["summary"]["start"]
        times,values=zip(*[(v[0],v[1]) for v in prior])
        positions=np.interp(np.arange(start,t+1),times,values)
        if len(positions)>3:
            positions=np.convolve(np.pad(positions,1,mode="edge"),[.25,.5,.25],"valid")
            positions[-1]=origin[0]
            for j,X in enumerate(positions):r["path"][start+j]=[*encode((X,68.)),6]
        r["summary"]["intermediate"]=hits
        r["summary"]["resolution"]="aerial" if arc else "departure"
        line={i:v for i,v in r["path"].items() if start<=i<=t}
        returning=return_to_play(fs,proof,t,origin,line)
        if returning:
            r["return"]=returning
            r["summary"]["reentry"]={k:v for k,v in returning.items() if k!="coordinates"}
        if arc:r["lift"]=arc
        return r
