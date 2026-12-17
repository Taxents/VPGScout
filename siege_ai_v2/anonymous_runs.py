"""Run review for anonymous 11v11 HUD shapes. No link to clubs, people or touches."""
from collections import Counter
from math import dist
from .radar_world import meters
from .runner_review import evaluate


def observations(frame):
    groups=[]
    for group in frame:
        if len(group)>11:return
        points={}
        for x,y,k,q in group:
            if q<180:continue
            if k in points or not 13<=x<=210 or not 10<=y<=118:return
            points[k]=meters(x,y)
        groups.append(points)
    if len(groups)==2:return groups


def vote(groups):
    """Two isolated, opposing deepest players near the centres of their own goals."""
    if groups is None or min(map(len,groups))<7:return
    ends=[]
    for sign in (1,-1):
        ordered=sorted(((sign*x,y,side) for side,row in enumerate(groups) for x,y in row.values()))
        x,y,side=ordered[0]
        if (x if sign==1 else x+105)>14 or abs(y-34)>11 or ordered[1][0]-x<3.5:return
        ends.append(side)
    if ends[0]!=ends[1]:return ends[0]


def directions(rows,cuts):
    """Local consensus only. Never propagate orientation through an outage or cut."""
    out=[None]*len(rows)
    votes=[vote(row) for row in rows]
    boundaries=sorted({0,len(rows)}|set(cuts)|{i for i,row in enumerate(rows) if not row or not any(row)})
    for start,stop in zip(boundaries,boundaries[1:]):
        for i in range(start,stop):
            if not rows[i] or not any(rows[i]):continue
            nearby=votes[max(start,i-18):min(stop,i+19)]
            left,right=nearby.count(0),nearby.count(1)
            if min(left,right)==0 and max(left,right)>=4:
                out[i]=int(right>0)
    return out


def build(stream,cuts):
    frames=stream['frames']
    if (stream.get('analysis_eligible') is not False or stream['fps']!=6
            or stream['layout'] not in ('discs','triangles') or len(stream['ball'])!=len(frames)):
        raise ValueError('Different anonymous timeline')
    cuts=set(cuts)
    rows=[observations(frame) for frame in frames]
    orientations=directions(rows,cuts)
    clips=[]
    ends={}
    count=0
    for a in range(0,len(rows)-6,2):
        b=a+6
        left=orientations[a]
        if left is None or any(orientations[i]!=left or (i>a and i in cuts) or not rows[i]
                or min(map(len,rows[i]))<8 for i in range(a,b+1)):continue
        count+=1
        for side in (0,1):
            sign=1 if left==side else -1
            attack=[r[side] for r in rows[a:b+1]]
            defence=[r[1-side] for r in rows[a:b+1]]
            for tid,p in attack[0].items():
                if tid not in attack[-1] or sign*(attack[-1][tid][0]-p[0])<4 or ends.get((side,tid),-1)>=a:continue
                entry=evaluate(attack,defence,tid,sign,6)
                if not entry:continue
                # A weaker nearby reading can invalidate a nearest-player comparison.
                disputed=False
                for i,(target,initial,final) in enumerate(entry['geometry'],a):
                    for j,limit in ((side,1.9),(1-side,min(dist(initial,target),dist(final,target))+1.2)):
                        if any(0<q<180 and dist(meters(x,y),target)<limit
                               for x,y,k,q in frames[i][j] if 13<=x<=210 and 10<=y<=118):
                            disputed=True
                if disputed:continue
                ends[side,tid]=b
                entry.update(first=a,last=b,side=side,direction=sign,defenders_min=min(map(len,defence)))
                entry['geometry']=[[[round(x,3),round(y,3)] for x,y in points] for points in entry['geometry']]
                clips.append(entry)
    return dict(schema=1,match_id=stream['match_id'],start=stream['start'],fps=6,samples=len(frames),
                layout=stream['layout'],eligible_windows=count,action_eligible=False,clips=clips,
                counts=dict(Counter(w['kind'] for w in clips)))

