"""Bounded interpolation for display only. Original observations are immutable."""
from collections import defaultdict, Counter
from .bridge_competition import wins
from math import hypot, isfinite


def distance(a,b):
    return hypot((a[0]-b[0])*105/194,(a[1]-b[1])*68/106)


def between(a,b,t):
    return [round(x+(y-x)*t,3) for x,y in zip(a,b)]


def curve(path,i,j,t):
    """Cubic Hermite candidate with two-sample velocity estimates on either side."""
    a,b=path[i],path[j]
    u=(t-i)/(j-i)
    if any(k not in path for k in (i-2,i-1,j+1,j+2)):
        return between(a,b,u)
    return [round(x+(y-x)*u*u*(3-2*u)+(j-i)*u*(1-u)*((1-u)*(x-p)-u*(q-y))/2,3)
            for x,y,p,q in zip(a,b,path[i-2],path[j+2])]


def stable_flanks(path,i,j,fps):
    a,b=path[i],path[j]
    for k,sign in ((i,-1),(j,1)):
        m,n=k+sign,k+2*sign
        if n not in path or m not in path:return False
        if distance(between(path[k],path[n],.5),path[m])>1.0:return False
        if distance(path[k],path[n])>1+24/fps:return False
        # Both independent velocity estimates must agree with the midpoint.
        if distance(between(path[k],path[n],-(j-i)/4),between(a,b,.5))>1.6:return False
    return True


def anonymous_continuity(path,i,j,fps):
    # A missing triangle can resume under another player's ID. Require velocity
    # evidence on each side, even when only one detection was missed.
    if i-1 not in path or j+1 not in path:return False
    mid=between(path[i],path[j],.5)
    for k,n in ((i,i-1),(j,j+1)):
        if distance(path[k],path[n])>1.1+12/fps:return False
        if distance(mid,between(path[k],path[n],-(j-i)/2))>1.2+6*(j-i)/fps:return False
    return True


def flank_support(track,strong,i,j,fps,boundaries,disputed,symbol):
    """Use a weak colour for display only when independent motion supports both ends."""
    if j-i-1>min(3,int(.5*fps)) or i<2:return False
    if any(t in boundaries for t in range(i-1,j+3)):return False
    if any((t,symbol) in disputed for t in range(i-2,j+3)):return False
    if not any(t in strong for t in (i,i-1,i-2)) or not any(t in strong for t in (j,j+1,j+2)):return False
    if not stable_flanks(track,i,j,fps):return False
    return all(distance(track[t],track[t+1])<=1.1+12/fps for t in (i-2,i-1,j,j+1))


def tracks(tr,kind,threshold=.82):
    result=defaultdict(dict)
    for i,f in enumerate(tr['frames']):
        if kind=='team':
            counts=Counter(p[0] for p in f[kind])
            for k,x,y,seg,q in f[kind]:
                if q>=threshold and counts[k]==1:result[k,seg][i]=(x,y)
        elif kind=='other':
            counts=Counter(p[2] for p in f[kind])
            for x,y,k in f[kind]:
                if counts[k]==1:result[k][i]=(x,y)
        elif f['ball']:result[0][i]=tuple(f['ball'])
    return result


def build(data,detail):
    tr=data['tracking']
    frames=tr['frames']
    fps=tr['fps']
    live=detail['live']
    if (len(live)!=len(frames) or fps!=detail['fps'] or fps<3 or not isfinite(fps)
            or data['match_id']!=detail['match_id'] or tr['start']!=detail['offset']):
        raise ValueError('Replay source mismatch')
    cuts=set(detail['cuts'])
    boundaries={i for i in range(len(frames)) if i in cuts or not live[i] or (i and not live[i-1])}
    disputed={(i,p['symbol']) for p in data.get('disputed_tracks',[]) for i in range(p['first'],p['last']+1)}
    contacts=detail.get('contacts')
    points=detail.get('contact_points')
    changes={i for e in data.get('control',{}).get('events',[]) for i in range(e['first'],e['last']+1)}
    fills=defaultdict(lambda:dict(team=[],other=[],ball=None))
    stats=Counter()
    spans=[]
    ambiguous=0
    def bodies(i):
        f=frames[i]
        return [p[1:3] for p in f['team']]+[p[:2] for p in f['other']]
    def contact(i):
        return (i in changes or not contacts or not points or i>=len(contacts) or i>=len(points)
                or contacts[i] or points[i])
    strong=tracks(tr,'team')
    # Give existing high-confidence paths priority over weaker proposals.
    for kind,paths,weak in (('team',strong,False),('other',tracks(tr,'other'),False),
                            ('team',tracks(tr,'team',.58),True),('ball',tracks(tr,'ball'),False)):
        ball=kind=='ball'
        if kind=='other':
            visible=defaultdict(list)
            for path in paths.values():
                for index in path:visible[index].append(path)
        for key,track in paths.items():
            prev=None
            for j,b in track.items():
                i,prev=prev,j
                if i is None or j==i+1:continue
                gap=j-i-1
                if gap>min(1 if ball else 6,int(fps*(1/6 if ball else 1)+1e-6)):continue
                extended=not ball and gap>min(3,int(fps*.5))
                if not live[i] or any(t in boundaries for t in range(i+1,j+1)):continue
                a=track[i]
                if not all(13<=x<=210 and 10<=y<=118 for x,y in (a,b)):continue
                if distance(a,b)>1.1+(38 if ball else 12)*(j-i)/fps:continue
                if kind=='team' and any((t,key[0]) in disputed for t in range(i,j+1)):continue
                if weak:
                    firm=strong.get(key,{})
                    if i in firm and j in firm:continue
                    if not flank_support(track,firm,i,j,fps,boundaries,disputed,key[0]):continue
                    if any(sum(distance(track[t],p)<2.5 for p in bodies(t))!=1 for t in (i,j)):continue
                    if any(sum(p[0]==key[0] for p in frames[t]['team'])!=1 for t in (i-2,i-1,i,j,j+1,j+2)):continue
                if kind=='other':
                    if not anonymous_continuity(track,i,j,fps) or i in boundaries or j+1 in boundaries:continue
                    if any(distance(track[t],p)<3 for t in (i,j) for p in frames[t]['other'] if p[2]!=key):continue
                if extended:
                    if fps!=6 or not stable_flanks(track,i,j,fps):continue
                    if not live[i-2] or any(t in boundaries for t in range(i-1,j+3)):continue
                    if kind=='team' and any((t,key[0]) in disputed for t in range(i-2,j+3)):continue
                    if any(sum(distance(pos,p)<2.5 for p in bodies(t))!=1 for t,pos in ((i,a),(j,b))):continue
                if ball:
                    # Require evidence of uninterrupted flight, including both flanks.
                    if i-1 not in track or j+1 not in track or i in boundaries or j+1 in boundaries:continue
                    if any(contact(t) for t in range(i-1,j+2)):continue
                    if max(distance(between(track[i-1],track[j+1],r),xy)
                           for r,xy in ((.25,a),(.75,b)))>1.3:continue
                    if any(distance(xy,p)<2.5 for t,xy in ((i,a),(j,b)) for p in bodies(t)):continue
                if kind=='other' and not wins(track,track,i,j,visible[i],visible[j]):
                    ambiguous+=1
                    continue
                proposals=[]
                for t in range(i+1,j):
                    xy=between(a,b,(t-i)/(j-i))
                    if not (13<=xy[0]<=210 and 10<=xy[1]<=118):break
                    if extended and distance(curve(track,i,j,t),xy)>.8:break
                    raw=frames[t][kind]
                    extra=fills.get(t,{}).get(kind,[])
                    if ball:
                        if raw or any(distance(xy,p)<2.5 for p in bodies(t)):break
                        entry=xy
                    else:
                        if len(raw)+len(extra)>=11:break
                        if kind=='team':
                            if any(p[0]==key[0] for p in raw+extra):break
                            entry=[key[0],*xy,key[1],0]
                        else:
                            if any(p[2]==key for p in raw+extra):break
                            entry=[*xy,key]
                        if any(distance(xy,p)<1.9 for p in bodies(t)):break
                        if t in fills and any(distance(xy,p)<1.9 for p in
                            [q[1:3] for q in fills[t]['team']]+[q[:2] for q in fills[t]['other']]):break
                    proposals.append((t,entry))
                if len(proposals)!=gap:continue
                spans.append(dict(kind=kind,key=key,left=i,right=j,method='motion-supported colour' if weak else 'linear',flank_checked=weak or extended or kind!='team'))
                for t,entry in proposals:
                    if ball:fills[t]['ball']=entry
                    else:fills[t][kind].append(entry)
                    stats[kind]+=1
    from .pitch_ball import supplement
    conflicts = supplement(data,detail,fills,spans,stats) or {}
    return dict(schema=4,ambiguous_other_gaps=ambiguous,ball_conflicts=conflicts,track_key=data.get('track_key'),method='bounded, display only',
                spans=spans,analysis_eligible=False,live_samples=[i for i,v in enumerate(live) if v],
                ball_stops=[i for i in range(len(frames)) if contact(i)],
                boundaries=sorted(boundaries),fills=dict(fills),counts=dict(stats))

