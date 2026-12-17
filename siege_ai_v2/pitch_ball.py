"""Missing radar ball estimates for replay. Never infer a controller from a fill."""
from .camera_pitch import aligned, calibration, transform
from .ball_timeline import boundaries_for, camera_motion
from .replay_motion import between, distance


def project_camera(data, detail):
    rows = aligned(data)
    model = calibration(data, rows)
    if not model:
        return {}, set(), set()
    bounds = boundaries_for(detail)
    votes, contested = camera_motion(detail, bounds)
    spans = {i:s['team'] for s in data['control']['spans'] for i in s['samples']}
    projected = {}
    ground = {}
    for i, ball in enumerate(detail['ball']):
        if not ball or i in bounds or ball[2] < .55:
            continue
        project = transform(rows.get(i, ()), model)
        point = project and project(*ball[:2])
        if not point:
            continue
        projected[i] = point
        sides = {src[i] for src in (votes, spans) if i in src}
        if len(sides) == 1 and i not in contested:
            ground[i] = next(iter(sides))
    # Require another location on the same side close in both time and space.
    supported = {i for i, side in ground.items()
                 if any(ground.get(j) == side and distance(projected[i], projected[j])
                        <= 1.2 + 15/detail['fps'] for j in (i-1, i+1))}
    return projected, supported, bounds | contested


def recover(raw, projected, supported, blocked, fps):
    """Both target and camera coordinates use the unrotated broadcast radar."""
    result = {}
    anchors = dict(raw)
    for i in sorted(supported):
        if i in raw or i in blocked:
            continue
        p = projected[i]
        if any(j in raw and not any(k in blocked for k in range(min(i,j), max(i,j)+1))
               and distance(raw[j], p) > 1.3 + 40*abs(i-j)/fps
               for j in (i-2,i-1,i+1,i+2)):
            continue
        anchors[i] = p
        result[i] = (p, 'camera at feet', i, i)
    ordered = sorted(anchors)
    for a,b in zip(ordered, ordered[1:]):
        if not 2 <= b-a <= min(5, fps*.85):
            continue
        if any(i in blocked or i not in projected for i in range(a,b+1)):
            continue
        if any(distance(anchors[i],projected[i]) > 1.8 for i in (a,b)):
            continue
        length = distance(anchors[a], anchors[b])
        if length > 1.1 + 38*(b-a)/fps:
            continue
        # The broadcast can show an airborne ball well above the projected
        # ground path. Reject lateral divergence, backward travel and large arcs.
        pending = {}
        for i in range(a+1,b):
            p = between(anchors[a],anchors[b],(i-a)/(b-a))
            x,y = projected[i]
            if abs(x-p[0])*105/194 > 1.6 or not -1.7 <= (p[1]-y)*68/106 <= 3.5:
                break
            if distance(projected[i],between(projected[i-1],projected[i+1],.5)) > 1.45:
                break
            pending[i] = (p, 'camera-checked path', a, b)
        else:
            result.update(pending)
    return result


def supplement(data, detail, fills, spans, stats):
    if not (data.get('projection',{}).get('fit') and data.get('control') and detail.get('ball')):
        return
    frames = data['tracking']['frames']
    ledger = data['control']
    if (len(detail['ball']) != len(frames) or ledger['track_key'] != data['track_key']
            or ledger['match_id'] != detail['match_id'] or ledger['fps'] != detail['fps']
            or ledger['start'] != detail['offset'] or ledger['model'] != detail['model']
            or detail['model'] != data['camera']['model']):
        raise ValueError('Unbound camera ball')
    raw = {i:f['ball'] for i,f in enumerate(frames) if f['ball']}
    projected, supported, blocked = project_camera(data, detail)
    candidates, conflicts = infer(raw,projected,supported,blocked,detail['fps'])
    existing = {i for i,f in fills.items() if f['ball']}
    added = set()
    for i,(p, method, a,b) in candidates.items():
        if i in conflicts or any(t in existing for t in range(a,b+1)):
            continue
        fills[i]['ball'] = [round(x,3) for x in p]
        stats['ball'] += 1
        if (a,b) not in added:
            spans.append(dict(kind='ball',key=0,left=a,right=b,method=method,flank_checked=False))
            added.add((a,b))
    return conflicts


def infer(raw, projected, supported, blocked, fps):
    # Only smooth an isolated contradiction when two flanking camera contacts
    # and the independent middle sighting agree. Keep the raw dot for inspection.
    conflicts = {}
    for i, dot in raw.items():
        if i not in projected or i in blocked or i-1 in raw or i+1 in raw:
            continue
        if not all(j in supported and j not in blocked and
                   distance(projected[j], dot) > 1.3 + 40/fps and
                   distance(projected[j], projected[i]) <= 1.2 + 15/fps for j in (i-1,i+1)):
            continue
        mid = between(projected[i-1],projected[i+1],.5)
        if distance(projected[i],mid) <= 1.2 and distance(dot,mid) > 1.3 + 40/fps:
            conflicts[i] = mid
    candidates = recover({i:p for i,p in raw.items() if i not in conflicts},
                         projected, supported, blocked, fps)
    return candidates, conflicts

