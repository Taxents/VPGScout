"""Camera paths hidden under the ball icon. The ball can veto but never position a player."""
from .camera_curve import observations, smooth
from .marker_witness import aligned
from .replay_motion import distance, between
from .short_motion import crossing, independent
from .trajectory import merge


def fit(k, a, b, path, cam, occupied, frames, temporal):
    left, right = path[a], path[b]
    if not 5 <= b-a <= 15 or min(left[3], right[3]) < .75:
        return
    inside = range(a+1,b)
    if any(not frames[i]['ball'] for i in inside):
        return
    marks = [i for i in inside if i in cam and cam[i][2] >= .65]
    if len(marks) < max(3, .3*(b-a-1)) or sum(cam[i][2] >= .72 for i in marks) < 2:
        return
    if max(j-i for i,j in zip([a]+marks, marks+[b])) > 6:
        return
    if distance(left,right) > 1.9*(b-a):
        return
    # Fit only the overhead markers and the two radar endpoints.
    pred = smooth(a,b,left,right,cam)
    checks = []
    endpoints = {}
    for i,p in pred.items():
        if not (13 <= p[0] <= 210 and 10 <= p[1] <= 118):
            return
        if i in cam and cam[i][2] >= .65 and distance(p,cam[i]) > 1.5:
            return
        if i > a and distance(pred[i-1],p) > 2.2:
            return
        if i in inside:
            if distance(p,between(pred[i-1],pred[i+1],.5)) > .55:
                return
            checks.append(distance(p,frames[i]['ball']))
        for other,q in occupied[i].items():
            if other == k:
                continue
            if distance(p,q) < 2.1 or (i > a and other in occupied[i-1]
                    and crossing(pred[i-1],p,occupied[i-1][other],q)):
                return
        for tick in (2*i,2*i+1):
            peaks = [v for v in temporal[tick].tolist() if v[6] == k and v[7] >= 190 and v[2] > max(v[3:6])]
            if any(distance(v,p) > 2.4 for v in peaks):
                return
            if i in (a,b) and len(peaks)==1 and distance(peaks[0],p) <= 1.35:
                endpoints[i] = tick
    if max(checks) > 2.25 or sum(d <= 1.4 for d in checks) < .75*len(checks):
        return
    if len(endpoints) != 2:
        return
    return dict(symbol=k,left=a,right=b,segment=left[2],end_segment=right[2],marked=marks,
                ticks=[endpoints[a],endpoints[b]],hz=12,method='ball icon occlusion',
                samples=[(i,pred[i]) for i in inside])


def recover(tr, layer, live, blocked, cam, temporal, scores):
    frames = tr['frames']
    if (layer.get('analysis_eligible') is not False or 'icon_windows' in layer or tr['fps'] != 6
            or len(temporal) != 2*len(frames) or len(live) != len(frames)):
        raise ValueError('Different icon timeline')
    paths, occupied, veto = observations(tr,layer,blocked)
    cuts = set(layer['boundaries'])
    offers = []
    for slot in tr['slots']:
        k = slot.get('symbol')
        if not k or slot['role']=='GK' or k not in cam:
            continue
        path = paths[k]
        times = list(path)
        for a,b in zip(times,times[1:]):
            if not 5 <= b-a <= 15 or not aligned(scores,a,b):
                continue
            if any(not live[i] or i in cuts or (i,k) in veto for i in range(a,b+1)):
                continue
            offer = fit(k,a,b,path,cam[k],occupied,frames,temporal)
            if offer:
                offers.append(offer)
    kept = merge(tr,layer,independent(offers,paths))
    layer['icon_windows'] = len(kept)
    return kept

