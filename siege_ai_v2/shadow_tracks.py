"""Shadow-only fragment graph. Both teams use the same solver, with no identity claims."""
from collections import defaultdict
from .path_cover import cover
from .replay_motion import between, distance, curve
from .weak_paths import colours, conflict, weak_points, contradicted


def _side(frames, raw, live, cuts, side, trace):
    paths = defaultdict(dict)
    starts = defaultdict(list)
    for t, frame in enumerate(frames):
        for x, y, key, score in frame[side]:
            if t in paths[key]:
                raise ValueError("Duplicate fragment at one tick")
            paths[key][t] = (x, y, score)
    for key, path in paths.items():
        starts[min(path)].append(key)
    labels = colours(raw) if side == 0 else None
    peaks = weak_points(raw, side)
    models = [{}, {}, {}]
    outgoing, incoming = defaultdict(set), defaultdict(set)
    options = {}
    records = {}
    for src, a in paths.items():
        i = max(a)
        if not live[i]:
            continue
        for j in range(i+1, min(i+13, len(frames))):
            if j in cuts or not live[j]:
                break
            dt = j-i
            for dst in starts[j]:
                b = paths[dst]
                edge = src, dst
                row = dict(side=side, src=src, dst=dst, end=i, start=j)
                if trace is not None:
                    trace.append(row)
                if distance(a[i], b[j]) > 1.1 + 2.05*dt:
                    row["decision"] = "unreachable"
                    continue
                ends = [(a, i, -1), (b, j, 1)]
                strong = all(t+s*u in p and p[t+s*u][2] >= 145
                             and live[t+s*u] and (not u or t+s*u+(s < 0) not in cuts)
                             for p, t, s in ends for u in range(3))
                if strong and conflict(labels, a, b, i, j):
                    row["decision"] = "colour disagreement"
                    continue
                # Compete under both flank velocities and each flank separately.
                # A short or low-quality fragment can block a link but cannot win display.
                mid = between(a[i][:2], b[j][:2], .5)
                residual = []
                for p, t, s in ends:
                    n = 2 if t+2*s in p else int(t+s in p)
                    pred = between(p[t][:2], p[t+s*n][:2], -dt/(2*n)) if n else p[t]
                    residual.append(distance(mid, pred))
                x, y = residual
                # Keep plausible alternatives even if their assignment score is
                # negative. A player may turn during occlusion. Either flank
                # can witness a feasible return without constant velocity.
                if min(x,y) <= .75 + .5*dt:
                    outgoing[src].add(dst)
                    incoming[dst].add(src)
                scores = (5-.20*dt-.7*(x+y)-.35*max(x,y),
                          4-.12*dt-1.6*x, 4-.12*dt-1.6*y)
                row["scores"] = [round(v, 3) for v in scores]
                for graph, gain in zip(models, scores):
                    if gain > 0:
                        graph[edge] = gain
                if not strong or dt == 1 or min(scores) <= 0:
                    row["decision"] = "competition only"
                    continue
                records[edge] = row
                row["decision"] = "unstable assignment"
                options[edge] = (i, j, a, b)
    solutions = [{(a,b): m for a,b,m in cover(graph, .55)} for graph in models]
    for edge, (i,j,a,b) in options.items():
        row = records[edge]
        row["margins"] = [s.get(edge) for s in solutions]
        if not all(edge in s for s in solutions):
            continue
        src, dst = edge
        # A simultaneous disappearance allows a swap even over a short gap.
        # Keep the association anonymous when the reachable sets overlap.
        competitors = outgoing[src] - {dst}
        predecessors = incoming[dst] - {src}
        if competitors or predecessors:
            row["decision"] = "ambiguous return"
            continue
        track = {t: p[t][:2] for p,t0,s in ((a,i,-1),(b,j,1))
                 for t in (t0,t0+s,t0+2*s)}
        points = {}
        for t in range(i+1, j):
            line = between(track[i], track[j], (t-i)/(j-i))
            bend = curve(track, i, j, t)
            if distance(line, bend) > 1.1:
                break
            pos = between(line, bend, .5)
            # With no direct measurement, require both independent endpoint
            # predictions to stay within the display error budget at every tick.
            if any(distance(pos, between(track[u],track[u+2*s],(t-u)/(2*s))) > 1.6
                   for u,s in ((i,-1),(j,1))):
                break
            if any(distance(pos, q) < 2 for q in frames[t][side]):
                break
            points[t] = pos
        if len(points) != j-i-1 or contradicted(peaks, points):
            row["decision"] = "geometry or competing observation"
            continue
        hits = sum(any(distance(pos,q) <= 1.35 for q in peaks[t]) for t,pos in points.items())
        if j-i > 7 and hits < (j-i-1)/2:
            row["decision"] = "unsupported long gap"
            continue
        row["decision"] = "pending"
        yield row, list(points.values())


def join(solo, raw, live, cuts, *, trace=None, consensus_only=False):
    if solo.get("analysis_eligible") or solo.get("fps", 6) != 6:
        raise ValueError("Expected anonymous 6 Hz input")
    frames = solo["frames"]
    if not len(raw) == len(live) == len(frames):
        raise ValueError("Unaligned inputs")
    cuts = set(cuts)
    pending = defaultdict(list)
    candidates = []
    # Independent proposal families. Neither sees the other's reservations.
    # Keep one copy of agreed links and veto conflicting assignments symmetrically.
    local = {}
    if not consensus_only:
        from .fragment_motion import join as conservative
        local = {(w["side"],w["src"],w["dst"]): w for w in
                 conservative(dict(frames=frames), raw, live, cuts)}
    for side in range(2):
        for row, points in _side(frames, raw, live, cuts, side, trace):
            same = local.pop((side,row["src"],row["dst"]), None)
            row["method"] = "both" if same else "graph"
            candidates.append((row, same["points"] if same else points))
    for w in local.values():
        candidates.append((dict(w, decision="pending"),w["points"]))
    claims = defaultdict(list)
    held = defaultdict(list)
    for w in solo.get("contrast", ()):
        for field in ("src","dst"):
            claims[w["side"],field,w[field]].append({})
        for t,p in enumerate(w["points"], w["end"]+1):
            held[t,w["side"]].append(p)
    for row, points in candidates:
        side = row["side"]
        for field in ("src","dst"):
            claims[side,field,row[field]].append(row)
        for t, p in enumerate(points, row["end"]+1):
            group = pending[t,side]
            if any(distance(p,q)<2 for q in held[t,side]):
                row["decision"] = "occupied"
            for other, q in group:
                if distance(p,q) < 2:
                    row["decision"] = other["decision"] = "overlap"
            group.append((row,p))
            if len(group) + len(frames[t][side]) + len(held[t,side]) > 11:
                for contender,_ in group:
                    contender["decision"] = "capacity"
    for group in claims.values():
        if len(group) > 1:
            for row in group:
                row["decision"] = "contested endpoint"
    links = []
    for row, points in candidates:
        if row["decision"] == "pending":
            row["decision"] = "accepted"
            links.append(dict(row, points=points, analysis_eligible=False))
    return links
