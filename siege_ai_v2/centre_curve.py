"""Validate overhead trajectories against paired, possibly misclassified disc centres."""
from .camera_curve import observations, smooth
from .disc_paths import reader
from .marker_witness import aligned
from .replay_motion import distance, between
from .short_motion import crossing, independent
from .trajectory import merge


def fit(k, a, b, left, right, cam, occupied, read):
    n = b-a-1
    if not 8 <= n <= 72 or min(left[3],right[3]) < .65 or distance(left,right) > 1+1.85*(b-a):
        return
    marks = [i for i in range(a+1,b) if i in cam and cam[i][2] >= .65]
    if len(marks) < .48*n or sum(cam[i][2]>=.75 for i in marks) < .32*n:
        return
    if max(j-i for i,j in zip([a]+marks, marks+[b])) > 7:
        return
    # Require direct evidence for each endpoint, not merely a plausible turn.
    for i,p in [(a,left),(b,right)]:
        if i in cam and cam[i][2] >= .65:
            if distance(p,cam[i]) > 1.65:
                return
            if cam[i][2] >= .75 and distance(p,cam[i]) <= 1.1:
                continue
        if not any(distance(p,u) <= 1.1 and any(v[6]==k and v[7]>=155 for v in (u,w))
                   for u,w in read(i)):
            return
    pred = smooth(a,b,left,right,cam)
    checks = []
    for i,p in pred.items():
        if not (13<=p[0]<=210 and 10<=p[1]<=118):
            return
        if i>a and distance(p,pred[i-1]) > 2.15:
            return
        if a<i<b and distance(p,between(pred[i-1],pred[i+1],.5)) > .55:
            return
        if i in marks and distance(cam[i],p) > 1.25:
            return
        for other,q in occupied[i].items():
            if other==k:
                continue
            if distance(p,q)<2 or i>a and other in occupied[i-1] and crossing(pred[i-1],p,occupied[i-1][other],q):
                return
        if i in (a,b):
            continue
        pairs = read(i)
        # A marker that cannot reach both anchors cannot be this player.
        if any(v[6]==k and v[7]>=210 and distance(v,p)>2.5
               and distance(v,left)<=1.5+2*(i-a) and distance(v,right)<=1.5+2*(b-i)
               for pair in pairs for v in pair):
            return
        nearby = [(u,w) for u,w in pairs if distance(p,u)<=1.5 and distance(p,w)<=1.9]
        if len(nearby)!=1:
            continue
        # A conflicting colour can only vote for geometry if that colour
        # is independently accounted for away from the candidate location.
        u,w = nearby[0]
        if any(v[6]!=k and v[7]>=190 and (v[6] not in occupied[i]
                or distance(occupied[i][v[6]],p)<4 or occupied[i][v[6]][3]<.65) for v in (u,w)):
            continue
        checks.append(i)
    if len(checks)<max(4,.33*n) or len(set(checks)&set(marks))<max(3,.19*n):
        return
    anchors = [a]+sorted(set(marks+checks))+[b]
    if max(j-i for i,j in zip(anchors,anchors[1:]))>4:
        return
    return dict(symbol=k,left=a,right=b,segment=left[2],end_segment=right[2],marked=marks,
                ticks=checks,hz=6,method='camera and disc centres',
                samples=[(i,pred[i]) for i in range(a+1,b)])


def recover(tr,layer,live,blocked,cam,primary,temporal,scores):
    n=len(tr['frames'])
    if (tr['fps']!=6 or len(live)!=n or len(primary)!=2*n or len(temporal)!=2*n
            or layer.get('analysis_eligible') is not False or 'centre_windows' in layer):
        raise ValueError('Different centre timeline')
    paths,occupied,veto=observations(tr,layer,blocked)
    cuts=set(layer['boundaries'])
    read=reader(primary,temporal)
    offers=[]
    for slot in tr['slots']:
        k=slot.get('symbol')
        if not k or slot['role']=='GK' or k not in cam:
            continue
        path=paths[k]
        times=list(path)
        for a,b in zip(times,times[1:]):
            if not 9<=b-a<=73 or not aligned(scores,a,b):
                continue
            if any(not live[i] or i in cuts or (i,k) in veto for i in range(a,b+1)):
                continue
            offer=fit(k,a,b,path[a],path[b],cam[k],occupied,read)
            if offer:
                offers.append(offer)
    kept=merge(tr,layer,independent(offers,paths))
    layer['centre_windows']=len(kept)
    return kept

