"""Candidate continuations of anonymous radar tracks. Never assigns a roster ID."""
from collections import defaultdict
from .replay_motion import distance,stable_flanks,between


def continuations(paths,frames,boundaries,fps):
    if fps!=6:return []
    starts=defaultdict(list)
    for k,path in paths.items():
        starts[min(path)].append(k)
    candidates=defaultdict(list)
    reverse=defaultdict(list)
    for k,left in paths.items():
        i=max(left)
        if i-2 not in left or i-1 not in left:continue
        a=left[i]
        for j in range(i+2,min(len(frames),i+8)):
            if j in boundaries:break
            for other in starts.get(j,()):
                right=paths[other]
                if j+2 not in right or j+1 not in right:continue
                b=right[j]
                if distance(a,b)>1+12*(j-i)/fps:continue
                window={t:left[t] for t in range(i-2,i+1)}
                window.update({t:right[t] for t in range(j,j+3)})
                if not stable_flanks(window,i,j,fps):continue
                candidates[k].append(other)
                reverse[other].append(k)
    result=[]
    for k,options in candidates.items():
        if len(options)!=1 or len(reverse[options[0]])!=1:continue
        other=options[0]
        i,j=max(paths[k]),min(paths[other])
        a,b=paths[k][i],paths[other][j]
        # Reject another triangle inside the corridor including the approaches.
        clear=True
        for t in range(i-2,j+3):
            xy=paths[k][t] if t<=i else paths[other][t] if t>=j else between(a,b,(t-i)/(j-i))
            if any(p[2] not in (k,other) and distance(p,xy)<4 for p in frames[t]['other']):
                clear=False
                break
        if clear:result.append((k,other,i,j))
    return result


def reverse_check(frames,fps,live,cuts):
    """Check forward links against a second pass in reverse chronological order."""
    from .lineup_tracking import opponent_tracks
    n=len(frames)
    raw=[[[x,y,1,1.] for x,y,_ in f['other']] for f in reversed(frames)]
    rev=opponent_tracks(raw,fps,live[::-1],[n-i for i in cuts])
    ids={}
    for i,rows in enumerate(reversed(rev)):
        for x,y,k in rows:
            key=i,x,y
            ids[key]=k if key not in ids else None
    prior={}
    veto=[]
    for i,f in enumerate(frames):
        for x,y,k in f['other']:
            r=ids.get((i,x,y))
            if k in prior:
                j,last=prior[k]
                if r is None or r!=last:veto.append((k,j,i))
            prior[k]=i,r
    return veto
