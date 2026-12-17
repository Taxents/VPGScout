"""Recover live play through transient scoreboard failures.

In Clubs the score box can fade whenever the camera moves near the overlay.
Treat the scoreboard as a clock and fixture identifier. A temporarily hidden
clock is not enough to discard an otherwise measurable passage of play.
"""
from itertools import groupby
import math
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .state_geometry import METRES


def time_bounds(clock,a,b):
    # A clock outlier often drops the first digit after half time. Use the
    # tightest pair of advancing observations that bracket the omission.
    before=[(round(t*6),v) for t,v in clock if a-96<=round(t*6)<=a]
    after=[(round(t*6),v) for t,v in clock if b<=round(t*6)<=b+96]
    candidates=[]
    for l,x in before:
        for h,y in after:
            if not (0<=x<y<=120*60 and .5<=(y-x)*6/(h-l)<=10.):continue
            support=sum(1 for t,v in before if t<l and 0<v<x and .5<=(x-v)*6/(l-t)<=10)
            support+=sum(1 for t,v in after if t>h and y<v and .5<=(v-y)*6/(t-h)<=10)
            if support or h-l<=60:
                candidates.append((h-l,-support,l,h,x,y))
    if candidates:return list(min(candidates)[2:])


def dots(row):
    """Deduplicate local maxima within a marker before counting a team."""
    result=[]
    for k in (2,3):
        targets=[p for p in row if p[k]>=136 and int(p[k])>=int(p[5-k])+15]
        keep=[]
        for p in sorted(targets,key=lambda p:-int(p[k])):
            x,y=map(float,p[:2])
            if not 10<=x<=212 or not 6<=y<=122:continue
            if any(math.dist(q,(x,y))<2.3 for q in keep):continue
            keep.append((x,y))
        result.append(np.array(keep,dtype=float).reshape(-1,2))
    return result


def continuous(t,field,radar):
    """A score-box transition is not always a change of view.

    Rejoin only a stable pitch flow or extensive agreement of individual,
    distinct HUD points on both teams. Never join based on coverage alone.
    """
    movement=field.get("flow",{}).get(t)
    if movement:
        zoom,delta,n,e=movement
        if n>=24 and e<=1.35 and abs(zoom-1)<.035 and math.hypot(*delta)<85:
            return "pitch"
    if not 0<t<len(radar):return
    counts=[]
    errors=[]
    for left,right in zip(dots(radar[t-1]),dots(radar[t])):
        if min(len(left),len(right))<5:return
        d=cdist(left*METRES,right*METRES)
        y,x=linear_sum_assignment(np.where(d<=2.65,d,500.))
        hits=d[y,x]
        hits=hits[hits<=2.65]
        counts.append(len(hits))
        errors.extend(hits)
    if min(counts)>=5 and sum(counts)>=14 and np.median(errors)<1.55:return "radar"


def evidence(t,observations,rows,radar,field):
    panel=observations[t]
    if panel["t"]!=t:raise ValueError("unbound source instrument")
    bodies=sum(1 for p in rows[5*t+2-t%2][3]
               if p[3]>=.57 and 11<p[2]<=64 and 20<p[0]<940 and 38<p[1]<514)
    count=[len(s) for s in dots(radar[t])]
    hud=min(count)>=4 and 11<=sum(count)<=29
    fit=field.get("lines",{}).get(t)
    line=bool(fit and fit[3]>=.76)
    flow=field.get("flow",{}).get(t)
    pan=bool(flow and flow[2]>=20 and flow[3]<=1.55)
    wide=panel["turf"]>=74 and 4<=bodies<=34
    supported=wide and (hud or line or pan and bodies>=7 and min(count)>=4)
    return wide,supported,hud,line,pan


def recover(live,cuts,rows,records,field,instruments,clock,*,heartbeat=lambda:None):
    """Expand only inside the verified fixture. Preserve all original live ticks."""
    if not (instruments and clock and len(records)==len(live)):return live,cuts,[]
    panels=instruments["rows"]
    geometry=field or {}
    updated=list(live)
    boundaries=set(cuts)
    report=[]
    for value,group in groupby(range(len(live)),key=live.__getitem__):
        if value:continue
        miss=list(group)
        a,b=miss[0],miss[-1]+1
        if not (0<a<b<len(live) and b<=min(len(panels),len(rows)//5) and b-a<=180):continue
        if not (bounds:=time_bounds(clock,a,b)):continue
        heartbeat()
        observed={i:evidence(i,panels,rows,records,geometry) for i in miss}
        starts=[]
        for wide,part in groupby(miss,key=lambda t:observed[t][0]):
            if not wide:continue
            block=list(part)
            if len(block)<3 or block[0]!=a and block[-1]!=b-1:continue
            # Camera cuts, caution close-ups, overlays and replays are kept
            # out unless the same play sensors still measure a wide pitch.
            counts=np.asarray([observed[t][1:] for t in block],int)
            if counts[:,0].sum()<.68*len(block):continue
            if not counts[:,1:3].any() and not (len(block)<=9 and counts[:,3].all()
                    and continuous(block[0],geometry,records) and continuous(block[-1]+1,geometry,records)):continue
            if len(block)>24 and counts[:,1].mean()<.5:continue
            if any(not counts[t:t+9,0].any() for t in range(0,len(block)-8)):continue
            starts.append((block[0],block[-1]+1,counts))
        for lo,hi,counts in starts:
            joins=[]
            for t in (lo,hi):
                if (t==lo and lo>a) or (t==hi and hi<b):
                    boundaries.add(t)
                    continue
                mode=continuous(t,geometry,records)
                if mode:
                    boundaries.discard(t)
                    joins.append([t,mode])
                else:boundaries.add(t)
            updated[lo:hi]=[True]*(hi-lo)
            report.append(dict(start=lo,end=hi,clock=bounds,confirmed=int(counts[:,0].sum()),
                               radar=int(counts[:,1].sum()),lines=int(counts[:,2].sum()),
                               flow=int(counts[:,3].sum()),joins=joins))
    return updated,boundaries,report
