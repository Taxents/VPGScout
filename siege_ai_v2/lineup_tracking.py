"""Link the match roster to kickoff symbols. Output is provisional until independently validated."""
from collections import Counter,defaultdict
import math
import numpy as np
from scipy.optimize import linear_sum_assignment
from .classic_radar import LABELS

# Expected relative positions in the opening shape. Depth measured from own goal,
# lateral position from attacking left. Never use these as observed coordinates.
ANCHORS={'GK':(3,53),'LB':(60,4),'RB':(60,102),'LCB':(49,33),'RCB':(49,73),
         'CB':(47,53),'LWB':(66,6),'RWB':(66,100),'CDM':(65,53),'LDM':(64,41),
         'RDM':(64,65),'LCM':(74,42),'RCM':(74,64),'CM':(75,53),'CAM':(80,53),
         'RM':(91,85),'LM':(91,21),'LAM':(87,25),'RAM':(87,81),
         'LW':(94,23),'RW':(94,83),'ST':(97,53),'LST':(95,42),'RST':(95,64),
         'LF':(90,41),'RF':(90,65),'CF':(91,53)}


def usable(row):
    return [p for p in row if 13<=p[0]<=210 and 11<=p[1]<=116]


def kickoff(rows):
    for i,fr in enumerate(rows):
        dots=[p for p in usable(fr) if p[2]==3 and p[3]>=.94]
        if len(dots)!=11:continue
        side=int(np.mean([p[0] for p in dots])>111)
        if sum((p[0]-111)*(2*side-1)>=-5 for p in dots)<10:continue
        if sum(p[2]==1 and p[3]>.85 for p in usable(fr))<8:continue
        if not any(j==2 and q>.9 and math.hypot(x-111,y-64)<19 for x,y,j,q in fr):continue
        return i,dots,side
    return None


def colored_opening(rows):
    """Some HUDs skip the black-ring reveal. Require a repeated full palette on one half."""
    previous={}
    palette=set(range(4,len(LABELS)))
    for i,fr in enumerate(rows):
        points=usable(fr)
        if not any(k==2 and q>.9 and math.hypot(x-111,y-64)<19 for x,y,k,q in points):
            previous.clear()
            continue
        current={}
        for side in (0,1):
            dots=[p for p in points if p[2]>=4 and p[3]>.94 and (p[0]-111)*(2*side-1)>=3]
            if len(dots)!=11 or {p[2] for p in dots}!=palette:continue
            if not any(abs(x-111)>80 and abs(y-64)<11 for x,y,k,q in dots):continue
            current[side]=sorted(dots,key=lambda p:p[2])
        if len(current)==1:
            side=next(iter(current))
            if side in previous and all(math.dist(a[:2],b[:2])<=5 for a,b in zip(previous[side],current[side])):
                return i-1,previous[side],side
        previous=current if len(current)==1 else {}
    return None


def opening_slots(slots,dots,side,compact=False):
    if len(slots)!=11 or len(dots)!=11 or len({p['role'] for p in slots})!=11:return []
    if not all(s['role'] in ANCHORS for s in slots):return []
    expected=np.array([ANCHORS[s['role']] for s in slots])
    if compact:
        # A defending side can start narrower with wide midfielders pulled back.
        expected=expected.astype(float)
        expected[:,1]=53+.45*(expected[:,1]-53)
        for j,s in enumerate(slots):
            if s['role'] in ('LM','RM','LAM','RAM'):expected[j,0]-=25
            if s['role'] in ('LB','RB','LCB','CB','RCB'):expected[j,0]-=10
    observed=np.array([[208-x,117-y] if side else [x-14,y-11] for x,y,*_ in dots])
    d=np.linalg.norm(expected[:,None]-observed[None,:],axis=2)
    a,b=linear_sum_assignment(d)
    if np.max(d[a,b])>23 or d[a,b].mean()>12:return []
    result=[]
    for i,j in zip(a,b):
        alternate=d.copy()
        alternate[i,j]=999
        u,v=linear_sum_assignment(alternate)
        margin=float(alternate[u,v].sum()-d[a,b].sum())
        result.append(dict(slots[i],point=dots[j][:2],margin=round(margin,2)))
    return result


def anchor_colors(rows,slots,fps,proof=None,offset=0):
    """Follow individual rings into the colour reveal, including a briefly covered dot."""
    xy=np.array([s['point'] for s in slots],dtype=float)
    votes=[Counter() for s in slots]
    reads=[Counter() for s in slots]
    clear=[Counter() for s in slots]
    missing=np.zeros(len(slots),dtype=int)
    reveals=defaultdict(list)
    for t,row in enumerate(rows[:round(5*fps)],offset):
        pts=[p for p in usable(row) if p[2]>=3 and p[3]>.72]
        reveal=len({k for x,y,k,q in pts if k>3 and q>=.92})>=8
        if not pts:
            missing+=1
            continue
        d=np.linalg.norm(xy[:,None]-np.array([p[:2] for p in pts])[None,:],axis=2)
        limit=2.2+np.minimum(12.,(1+missing)*20/fps)
        cost=np.where(d<=limit[:,None],d,999)
        a,b=linear_sum_assignment(cost)
        missing+=1
        for i,j in zip(a,b):
            if cost[i,j]>=999 or missing[i]>2*fps:continue
            x,y,k,q=pts[j]
            xy[i]=(x,y)
            missing[i]=0
            if k>3 and q>=.8:
                # The reveal is often only two fully opaque samples. Faded
                # blue/purple icons have much less reliable colour.
                votes[i][k]+=q*q*(12 if reveal else 1)
                reads[i][k]+=1
                clear[i][k]+=int(reveal)
                if reveal and q>=.94:
                    reveals[i,k].append([t,x,y,q])
    score=np.array([[c[k] for k in range(4,len(LABELS))] for c in votes])
    a,b=linear_sum_assignment(-score)
    for i,j in zip(a,b):
        support=float(score[i,j])
        alternate=score.copy()
        alternate[i,j]=-999
        u,v=linear_sum_assignment(-alternate)
        separation=score[a,b].sum()-alternate[u,v].sum()
        if slots[i]['margin']>=4 and support>=1.55 and separation>=1.5 and reads[i][j+4]>=2:
            slots[i].update(symbol=int(j)+4,support=round(support,2),
                            clear=clear[i][j+4],reads=reads[i][j+4])
            if proof is not None and clear[i][j+4]==1 and len(reveals[i,j+4])==1:
                proof.append([int(j)+4,*reveals[i,j+4][0]])
    return slots


def symbol_tracks(rows,fps,excluded=(),live=None,cuts=()):
    """Reacquire a unique colour only from repeated reads. Conflicts and long gaps break tracks."""
    last={}
    segments=Counter()
    traces=defaultdict(list)
    cuts=set(cuts)
    for i,row in enumerate(rows):
        if i in cuts:last.clear()
        if live is not None and not live[i]:
            last.clear()
            continue
        options=defaultdict(list)
        for x,y,k,q in usable(row):
            if k>=4 and k not in excluded and q>=.58:options[k].append((q,x,y))
        if len(options)<5:continue
        for k,items in options.items():
            prev=last.get(k)
            gap=(i-prev[0])/fps if prev else 100
            ranked=[]
            for q,x,y in items:
                d=math.hypot(x-prev[1],y-prev[2]) if prev else 0
                if gap<=.85 and d>3+gap*23:continue
                ranked.append((q-(d*.024 if gap<=.85 else 0),q,x,y))
            if not ranked:continue
            ranked.sort(reverse=True)
            score,q,x,y=ranked[0]
            if len(ranked)>1 and score-ranked[1][0]<.10:continue
            if gap>.85:
                if q<.86:continue
                segments[k]+=1
            last[k]=(i,x,y)
            traces[k,segments[k]].append((i,x,y,q))
    out=[{} for _ in rows]
    for (k,seg),obs in traces.items():
        if len(obs)<3 or sum(q>.8 for i,x,y,q in obs)<2:continue
        for i,x,y,q in obs:
            out[i][k]=[x,y,seg,q]
    return out


def opponent_tracks(rows,fps,live=None,cuts=()):
    """Motion-only tracklets for identical triangles. Recycle neither IDs nor names."""
    active={}
    next_id=0
    tracks=defaultdict(list)
    cuts=set(cuts)
    for i,row in enumerate(rows):
        if i in cuts:active.clear()
        if live is not None and not live[i]:
            active.clear()
            continue
        active={k:o for k,o in active.items() if i-o[0]<=.55*fps}
        pts=[p for p in usable(row) if p[2]==1 and p[3]>=.84]
        if len(pts)<4 or len(pts)>14:continue
        ids=list(active)
        taken=set()
        if ids:
            pred=[]
            limits=[]
            for k in ids:
                j,x,y,vx,vy=active[k]
                dt=(i-j)/fps
                pred.append([x+vx*dt,y+vy*dt])
                limits.append(2+dt*19)
            dist=np.linalg.norm(np.array(pred)[:,None]-np.array([p[:2] for p in pts])[None],axis=2)
            dist[dist>np.array(limits)[:,None]]=999
            a,b=linear_sum_assignment(dist)
            for u,v in zip(a,b):
                k=ids[u]
                if dist[u,v]>=999:continue
                if ((dist[u,:]<dist[u,v]+1.2).sum()>1 or (dist[:,v]<dist[u,v]+1.2).sum()>1):
                    active.pop(k,None)
                    continue
                x,y=pts[v][:2]
                j,px,py,vx,vy=active[k]
                active[k]=(i,x,y,.5*(vx+(x-px)*fps/(i-j)),.5*(vy+(y-py)*fps/(i-j)))
                taken.add(v)
                tracks[k].append((i,x,y))
        for j,(x,y,_,q) in enumerate(pts):
            if j in taken:continue
            next_id+=1
            active[next_id]=(i,x,y,0,0)
            tracks[next_id].append((i,x,y))
    out=[[] for _ in rows]
    for k,obs in tracks.items():
        if len(obs)>=3:
            for i,x,y in obs:out[i].append([x,y,k])
    return out


def vpg_slots(players,side):
    """Keep ambiguous left/right slots unassigned. A position index alone cannot verify a name."""
    members=[p for p in players if p['side']==side]
    grouped=defaultdict(list)
    for p in members:grouped[p['role']].append(p)
    out=[]
    for role,group in grouped.items():
        if len(group)==1:
            out.append(dict(role=role,uid=None,tags=[],suggestion=None))
            continue
        layout={('CB',2):['LCB','RCB'],('CB',3):['LCB','CB','RCB'],('CM',2):['LCM','RCM'],
                ('CDM',2):['LDM','RDM'],('CAM',3):['LAM','CAM','RAM'],('ST',2):['LST','RST']}
        for label in layout.get((role,len(group)),[]):
            out.append(dict(role=label,uid=None,tags=[],suggestion=None))
    return role_candidates(out,players,side)


def role_candidates(slots,players,side):
    """Suggest unique fixture roles separately from OCR and exact matches."""
    known={s.get('uid') or s.get('suggestion') for s in slots}
    roles=defaultdict(list)
    for p in players:
        if p['side']==side:
            roles[p['role']].append(p['uid'])
    counts=Counter(s['role'] for s in slots)
    matched=[]
    for slot in slots:
        s=slot.copy()
        ids=roles[s['role']]
        if (not s.get('conflict') and not s.get('uid') and not s.get('suggestion') and counts[s['role']]==1
                and len(ids)==1 and ids[0] not in known):
            s['role_hint']=ids[0]
        matched.append(s)
    return matched


def opening_triangles(tracks,players,side,opening_index,fps):
    """Keep opening roles only on the original uninterrupted opposition tracklet."""
    slots=vpg_slots(players,side)
    if len(slots)!=11:return []
    votes=defaultdict(Counter)
    window=tracks[opening_index:opening_index+round(2*fps)]
    for frame in window:
        by_point={tuple(p[:2]):p[2] for p in frame}
        if len(by_point)!=11:continue
        for s in opening_slots(slots,frame,side):
            if s['margin']>=4:
                votes[s['role']][by_point[tuple(s['point'])]]+=1
    result=[]
    first={p[2] for p in tracks[opening_index]}
    for slot in slots:
        ids=votes[slot['role']]
        if len(ids)!=1:continue
        track,reads=next(iter(ids.items()))
        if track in first and reads>=max(3,round(.5*fps)):
            result.append(dict(slot,track=track,reads=reads))
    counts=Counter(s['track'] for s in result)
    return [s for s in result if counts[s['track']]==1]


def make_report(rows,fps,lobby,players,start,live=None,cuts=(),layout='circles'):
    if live is not None:
        if len(live)!=len(rows):raise ValueError('Symbol timeline mismatch')
        rows=[row if ok else [] for row,ok in zip(rows,live)]
    if layout=='triangles':
        from . import triangle_radar as alt
        opening=alt.opening(rows,fps)
        if not lobby:return None
    elif layout=='circles':
        opening=kickoff(rows) or colored_opening(rows)
    else:
        raise ValueError('Unknown radar layout')
    if not opening:return None
    i,dots,side=opening
    if lobby and side!=lobby['side']:return None
    rows=[[] for _ in range(i)]+rows[i:]
    slots=role_candidates(lobby['slots'],players,side) if lobby else vpg_slots(players,side)
    direct=dots[0][2]!=3
    seeded=opening_slots(slots,dots,side,compact=layout=='triangles')
    if direct and not seeded and np.ptp([p[1] for p in dots])<65:
        seeded=opening_slots(slots,dots,side,compact=True)
    weak=[]
    cuts=set(cuts)
    if seeded:
        if layout=='triangles':
            alt.bind(rows[i:],seeded,fps,{t-i for t in cuts})
        else:
            end=min((j for j in cuts if j>i),default=len(rows))
            anchor_colors(rows[i:end],seeded,fps,weak,i)
    excluded=set()
    if direct and layout=='circles':
        # Red opposition triangles can be mistaken for the same circle colour.
        crowded=Counter()
        for fr in rows[i:i+round(fps)]:
            colors=Counter(k for x,y,k,q in usable(fr) if k>=4 and q>.94)
            crowded.update(k for k,n in colors.items() if n>=4)
        excluded={k for k,n in crowded.items() if n>=2}
        initial={tuple(p[:2]):p[2] for p in dots}
        for slot in seeded:
            if slot.get('symbol') in excluded or slot.get('symbol')!=initial[tuple(slot['point'])]:
                for field in ('symbol','support','clear','reads'):slot.pop(field,None)
    cuts=set(cuts)
    team=symbol_tracks(rows,fps,excluded,live,cuts)
    opponents=opponent_tracks(rows,fps,live,cuts)
    triangles=opening_triangles(opponents,players,1-side,i,fps)
    frames=[]
    for fr,obs,opp in zip(rows,team,opponents):
        balls=[p[:2] for p in usable(fr) if p[2]==2 and p[3]>.85]
        frames.append(dict(team=[[k,*v] for k,v in sorted(obs.items())],other=opp,
                           ball=balls[0] if len(balls)==1 and len(obs)>=4 else None))
    counts=Counter(k for frame in team for k in frame)
    return dict(start=start,fps=fps,opening_s=round(start+i/fps,3),side=side,slots=seeded,
                weak_reveals=weak if not direct else [],triangles=triangles,status='review only',opening_mode='triangles' if layout=='triangles' else ('colour' if direct else 'rings'),
                excluded=[LABELS[k] for k in sorted(excluded)],
                counts={LABELS[k]:counts[k] for k in range(4,len(LABELS))},frames=frames)
