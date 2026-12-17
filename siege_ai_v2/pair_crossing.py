"""Pairwise hypotheses for anonymous playback during short same-team occlusions."""
from collections import Counter,defaultdict
from itertools import combinations
from math import dist
from .replay_motion import between,curve,distance
from .bridge_competition import mismatch


def signature(track,lo,hi):
    votes=Counter(p[2] for t in range(lo,hi) if (p:=track.get(t)) and p[2])
    if not votes:return
    top=votes.most_common(1)[0]
    if top[1]>=2 and 2*top[1]>sum(votes.values()):return top[0]


def edges(path,t,direction):
    result={}
    for i in range(t,t+3*direction,direction):
        if i not in path or not path[i][3]:break
        result[i]=path[i][:2]
    return result


def solve(pair,exits,i,j,tracks,frames):
    # Compare both permutations using only visible motion at the two ends.
    left=[edges(tracks[k],i,-1) for k in pair]
    right=[edges(tracks[k],j,1) for k in exits]
    if not all(len(e)>=2 for e in left+right):return
    errors=[[mismatch(a,b,i,j) for b in right] for a in left]
    same=errors[0][0]+errors[1][1]
    swapped=errors[0][1]+errors[1][0]
    if swapped<same+.45 or max(errors[0][0],errors[1][1])>1.3+(j-i)*.8:return
    links=[]
    moving=[]
    for src,dst in zip(pair,exits):
        a,b=tracks[src],tracks[dst]
        if src==dst:
            if any(t not in a for t in range(i,j+1)):return
            moving.append({t:a[t][:2] for t in range(i,j+1)})
            continue
        end,start=max(a),min(b)
        if not i<=end<start<=j or start-end>7:return
        if any(t not in a for t in range(i,end+1)) or any(t not in b for t in range(start,j+1)):return
        pa=edges(a,end,-1)
        pb=edges(b,start,1)
        if len(pa)<2 or len(pb)<2:return
        if mismatch(pa,pb,end,start)>1.3+.75*(start-end):return
        pts={**pa,**pb}
        mid={}
        for t in range(end+1,start):
            xy=curve(pts,end,start,t)
            if distance(xy,between(pa[end],pb[start],(t-end)/(start-end)))>1.1:return
            if len(frames[t][0])>=11 or any(distance(p,xy)<.95 for p in frames[t][0]):return
            mid[t]=xy
        run=[pa[end-1],pa[end],*mid.values(),pb[start],pb[start+1]]
        if any(distance(x,y)>2.05 for x,y in zip(run,run[1:])):return
        if any(distance(between(x,z,.5),y)>1.12 for x,y,z in zip(run,run[1:],run[2:])):return
        moving.append({t:(a[t][:2] if t<=end else b[t][:2] if t>=start else mid[t]) for t in range(i,j+1)})
        links.append(dict(src=src,dst=dst,end=end,start=start,points=list(mid.values())))
    if not links:return
    if any(distance(moving[0][t],moving[1][t])<.95 for t in range(i,j+1)):return
    return dict(first=i,last=j,incoming=list(pair),outgoing=list(exits),links=links,
                cost=round(same,3),alternative=round(swapped,3))


def proposals(rows,frames,cuts):
    if len(rows)!=len(frames):raise ValueError('Different crossing timeline')
    tracks=defaultdict(dict)
    for t,(group,_) in enumerate(frames):
        labels={(x,y):k for x,y,q,_,_,_,k,s,*_ in rows[t].tolist() if s>=165 and q>=165 and 4<=k<=14}
        for x,y,k,q in group:
            tracks[k][t]=(x,y,labels.get((x,y)) if q else None,q)
    for i,(group,_) in enumerate(frames):
        for p,q in combinations(group,2):
            if not p[3] or not q[3] or dist(p[:2],q[:2])>6:continue
            pair=p[2],q[2]
            if min(max(tracks[k]) for k in pair)>i+3:continue
            colours=[signature(tracks[k],i-5,i) for k in pair]
            if not all(colours) or colours[0]==colours[1]:continue
            if any(tracks[k][i][2] not in (None,c) for k,c in zip(pair,colours)):continue
            for j in range(i+2,min(len(frames),i+10)):
                if j-1 in cuts or j in cuts:break
                options=defaultdict(list)
                for x,y,k,v in frames[j][0]:
                    if not v or min(dist([x,y],z[:2]) for z in (p,q))>4*(j-i)+2:continue
                    colour=signature(tracks[k],j,j+5)
                    if colour:options[colour].append(k)
                if any(len(options[c])!=1 for c in colours):continue
                exits=tuple(options[c][0] for c in colours)
                if pair==exits or pair[0]==exits[1] or pair[1]==exits[0]:continue
                if any(tracks[k][j][2] not in (None,c) for k,c in zip(exits,colours)):continue
                if dist(*(tracks[k][j][:2] for k in exits))<5:continue
                choice=solve(pair,exits,i,j,tracks,frames)
                if choice:
                    yield dict(choice,colours=colours)
                    break


def resolve(rows,frames,cuts):
    options=list(proposals(rows,frames,set(cuts)))
    left,right=defaultdict(set),defaultdict(set)
    for event in options:
        for link in event['links']:
            left[link['src']].add(link['dst'])
            right[link['dst']].add(link['src'])
    reserved=set()
    used=set()
    added=defaultdict(list)
    result=[]
    for e in sorted(options,key=lambda e:e['cost']-e['alternative']):
        if any(len(left[p['src']])!=1 or len(right[p['dst']])!=1 or ('src',p['src']) in used
               or ('dst',p['dst']) in used for p in e['links']):continue
        window={(t,k) for k in e['incoming']+e['outgoing'] for t in range(e['first'],e['last']+1)}
        if reserved & window:continue
        proposed=defaultdict(list)
        for link in e['links']:
            for t,xy in enumerate(link['points'],link['end']+1):proposed[t].append(xy)
        if any(len(frames[t][0])+len(added[t])+len(pts)>11 or
               any(distance(p,q)<1.9 for p in pts for q in added[t]) for t,pts in proposed.items()):continue
        for t,pts in proposed.items():added[t].extend(pts)
        for p in e['links']:used.update([('src',p['src']),('dst',p['dst'])])
        reserved.update(window)
        result.append(e)
    return sorted(result,key=lambda e:e['first'])
