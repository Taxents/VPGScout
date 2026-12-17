"""Camera corroboration for short gaps between linked radar observations."""
from collections import defaultdict
from .camera_pitch import aligned, calibration, transform
from .replay_motion import between, distance


def prepare(data):
    if not data.get('projection', {}).get('fit'):
        return
    rows = aligned(data)
    model = calibration(data, rows)
    if not model:
        return
    reads = defaultdict(list)
    for path in data.get('camera_tracks', []):
        if not path.get('checked') or path.get('conflicts'):
            continue
        k = path['symbol']
        for i,x,y,h,q in path['reads']:
            if q >= .68 and 14 <= h <= 72:
                reads[i,k].append((path,x,y))
    blocked = {(i,w['symbol']) for w in data.get('disputed_tracks', [])
               for i in range(w['first'],w['last']+1)}
    return rows,model,reads,blocked


def bridge(tr, context, k, a, b, boundaries):
    """Use only other colours for the camera transform and actual dots for both ends."""
    rows,model,reads,blocked = context
    frames,fps = tr['frames'],tr['fps']
    if not 0 <= a < b < len(frames) or not 2 <= b-a <= 1+int(.67*fps):
        return
    if any(t in boundaries for t in range(a+1,b+1)):
        return
    if any((t,k) in blocked for t in range(a,b+1)):
        return
    anchors = [[p for p in frames[i]['team'] if p[0]==k] for i in (a,b)]
    if not all(len(z)==1 and z[0][4]>=.82 for z in anchors):
        return
    start,end = (z[0] for z in anchors)
    segment = start[3]
    if segment != end[3] or distance(start[1:3],end[1:3]) > 1.1 + 12*(b-a)/fps:
        return
    path = None
    samples = []
    prev = start[1:3]
    for i in range(a+1,b):
        seen = reads.get((i,k),[])
        if len(seen)!=1:
            return
        mark,x,y = seen[0]
        if path is not None and mark is not path:
            return
        path = mark
        team = frames[i]['team']
        if len(team)>=11 or any(p[0]==k for p in team):
            return
        peers = [r for r in rows.get(i,[]) if r[-1]!=k]
        if len(peers)<3:
            return
        project = transform(peers,model)
        point = project and project(x,y)
        if not point:
            return
        point = [round(u,2) for u in point]
        if (distance(point,prev)>1.1+12/fps or
                distance(point,between(start[1:3],end[1:3],(i-a)/(b-a)))>1.8):
            return
        if any(distance(point,p[1:3])<2 for p in team):
            return
        samples.append(point)
        prev = point
    if distance(prev,end[1:3])>1.1+12/fps:
        return
    # Match the camera track to the radar segment using independent samples.
    links = [i for i,seg,_ in path['agreements'] if seg==segment and (i<=a or i>=b)
             and min(abs(a-i),abs(b-i))<=fps
             and not any(t in boundaries for t in range(min(i,a)+1,max(i,b)+1))]
    if not links or any(seg!=segment for _,seg,_ in path['agreements']):
        return
    # The radar chord is usually steadier for one missed dot. Give the
    # camera more influence with time away from the observations.
    weight = min(.5, .15 + .09*len(samples))
    fused = []
    for j,point in enumerate(samples,1):
        chord = between(start[1:3],end[1:3],j/(b-a))
        xy = between(chord,point,weight)
        if any(distance(xy,p[1:3])<1.9 for p in frames[a+j]['team']):
            return
        fused.append(xy)
    return dict(first=a,last=b,segment=segment,camera=path['segment'],points=fused,
                projections=samples,camera_weight=weight,
                sightings=sorted(set(links)),action_eligible=False)


def find(tr,context,symbol,points,result,boundaries):
    if not context:
        return []
    bridges = []
    for left,right in zip(points,points[1:]):
        a,tid = left[:2]
        b = right[0]
        if right[1]!=tid or b<=a+1 or b-a>1+int(.67*tr['fps']):
            continue
        if not all(result.frames[i].is_live for i in range(a,b+1)):
            continue
        if any(i in result.cuts for i in range(a+1,b+1)):
            continue
        row = bridge(tr,context,symbol,a,b,boundaries)
        if row:
            bridges.append(row)
    return bridges



def conflicts(tr, motion, players):
    """Reject entire overlapping estimates instead of selecting by roster order."""
    proposals = defaultdict(list)
    rejected = set()
    for player in players:
        pos = player.get('position_review') or {}
        for gap in pos.get('bridges', ()):
            for i,xy in enumerate(gap['points'],gap['first']+1):
                proposals[i].append((pos['symbol'],xy,id(gap)))
    for i,rows in proposals.items():
        fills = motion['fills'].get(i) or motion['fills'].get(str(i),{})
        extra = fills.get('team',[])
        keys = [k for k,_,_ in rows]
        if (len(set(keys))!=len(keys) or
                len(tr['frames'][i]['team'])+len(set(keys).union(r[0] for r in extra))>11):
            rejected.update(key for _,_,key in rows)
            continue
        for k,xy,key in rows:
            if (any(j!=k and distance(xy,q)<1.9 for j,q,_ in rows)
                    or any(r[0]!=k and distance(xy,r[1:3])<1.9 for r in extra)):
                rejected.add(key)
    return rejected

