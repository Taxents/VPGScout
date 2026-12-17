"""Describe movement relative to a single continuously observed opponent."""
from math import hypot
from .radar_world import meters


def measure(frames, symbol, first, last, fps):
    if not (0 <= first < last < len(frames) and fps >= 3 and last-first >= .8*fps):
        return
    rivals = []
    actor = []
    gaps = []
    room = []
    opponent = None
    segment = None
    for i in range(first,last+1):
        row = frames[i]
        dots = [p for p in row['team'] if p[0]==symbol]
        if len(dots)!=1 or dots[0][4]<.82 or not 8<=len(row['other'])<=11:
            return
        _,u,v,s,_ = dots[0]
        if segment is not None and segment!=s:
            return
        segment = s
        if not (13<=u<=210 and 10<=v<=118):
            return
        x,y = meters(u,v)
        candidates = {}
        for a,b,k in row['other']:
            if k in candidates or not (13<=a<=210 and 10<=b<=118):
                return
            candidates[k] = meters(a,b)
        ranked = sorted((hypot(a-x,b-y),k) for k,(a,b) in candidates.items())
        if opponent is None:
            if ranked[0][0]>10 or ranked[1][0]-ranked[0][0]<1.25:
                return
            opponent = ranked[0][1]
        if opponent not in candidates:
            return
        a,b = candidates[opponent]
        if actor and max(hypot(x-actor[-1][0],y-actor[-1][1]),
                         hypot(a-rivals[-1][0],b-rivals[-1][1]))>1.1+12/fps:
            return
        # A close crossing between triangles could swap the opponent track.
        if any(hypot(a-r,b-t)<1.9 for k,(r,t) in candidates.items() if k!=opponent):
            return
        actor.append((x,y))
        rivals.append((a,b))
        gaps.append(hypot(x-a,y-b))
        room.append(ranked[0][0])
    dx,dy = (b-a for a,b in zip(actor[0],actor[-1]))
    rx,ry = (b-a for a,b in zip(rivals[0],rivals[-1]))
    travel = hypot(dx,dy)
    if travel<3:
        return
    delta = gaps[-1]-gaps[0]
    # Require the player's own displacement to contribute to the change.
    start = gaps[0]
    fixed = hypot(actor[-1][0]-rivals[0][0],actor[-1][1]-rivals[0][1])
    if delta>=3 and fixed-start>=1.8 and min(gaps[-2:])-max(gaps[:2])>=1.5:
        kind = 'Gained separation'
    elif delta<=-3 and fixed-start<=-1.8 and max(gaps[-2:])-min(gaps[:2])<=-1.5 and gaps[-1]<=4:
        kind = 'Closed on opponent'
    elif (max(gaps)<=6 and max(gaps)-min(gaps)<=2 and hypot(rx,ry)>=3
          and dx*rx+dy*ry>=.85*travel*hypot(rx,ry)):
        kind = 'Moved together'
    else:
        return
    return dict(kind=kind,opponent=opponent,start_m=round(start,1),end_m=round(gaps[-1],1),
                nearest_end_m=round(room[-1],1),action_eligible=False)

