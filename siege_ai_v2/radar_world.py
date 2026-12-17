"""Observed FC radar positions for the Studio pitch. Candidate identities stay in review."""
from collections import Counter,defaultdict
from dataclasses import dataclass
import math


SIDES=('HOME','AWAY')


@dataclass
class Reconstruction:
    frames: list
    cuts: set
    summary: dict
    identities: dict
    orientation: list


def meters(x,y,flip=False):
    """Use a fixed home-attacks-right convention, retaining raw coordinates in the lineup."""
    if not (13<=x<=210 and 10<=y<=118):raise ValueError('Outside the radar')
    x=max(0,min(105,(x-14)*105/194))
    y=max(0,min(68,(y-11)*68/106))
    return (105-x,68-y) if flip else (x,y)


def directions(tr,live,cuts):
    """Resolve direction from repeated GK samples within each uninterrupted view."""
    keepers=[s['symbol'] for s in tr['slots'] if s.get('symbol') and s.get('role')=='GK'
             and s.get('margin',0)>=4 and s.get('clear',0)>=2]
    frames=tr['frames']
    out=[None]*len(frames)
    if len(keepers)!=1:return out
    votes=[]
    left=0
    radius=round(4*tr['fps'])
    def fill(stop):
        lo=hi=positive=0
        for i in range(left,stop):
            while hi<len(votes) and votes[hi][0]<=i+radius:
                positive+=votes[hi][1]
                hi+=1
            while lo<hi and votes[lo][0]<i-radius:
                positive-=votes[lo][1]
                lo+=1
            if hi-lo>=3 and positive in (0,hi-lo):out[i]=bool(positive)
    for i,f in enumerate(frames):
        if i in cuts or not live[i]:
            fill(i)
            votes.clear()
            left=i if live[i] else i+1
        if not live[i]:continue
        markers=[p for p in f['team'] if p[0]==keepers[0] and p[4]>=.9]
        if len(markers)!=1:continue
        _,x,y,_,_=markers[0]
        if abs(y-64)>32 or 51<x<171:continue
        # A home keeper at the right end, or an away keeper at the left, requires rotation.
        votes.append((i,(x>=171)!=(tr['side']==1)))
    fill(len(frames))
    return out


def _continuous(points,fps,limit,buffer,seconds):
    """Keep actual observations with a plausible neighbour. No interpolated locations."""
    for j,(i,x,y,*_) in enumerate(points):
        for k in (j-1,j+1):
            if k<0 or k>=len(points):continue
            t,u,v,*_=points[k]
            dt=abs(t-i)/fps
            if 0<dt<=seconds and math.hypot(u-x,v-y)<=buffer+limit*dt:
                yield j
                break


def _ball(data,detail,indices,epochs,directions):
    """Use a visible radar ball first. Permit a camera location only on a settled contact."""
    tr=data['tracking']
    frames=tr['frames']
    direct={}
    by_epoch=defaultdict(list)
    for i in indices:
        point=frames[i].get('ball')
        if not point or not 13<=point[0]<=210 or not 10<=point[1]<=118:continue
        x,y=meters(*point,directions[i])
        by_epoch[epochs[i]].append((i,x,y))
    for group in by_epoch.values():
        for j in _continuous(group,tr['fps'],40,1.3,.52):
            i,x,y=group[j]
            direct[i]=(x,y,'radar')
    from .camera_pitch import aligned,calibration,transform
    rows=aligned(data)
    model=calibration(data,rows)
    if not model:return direct,{}
    transforms={i:project for i,points in rows.items() if i in indices and (project:=transform(points,model))}
    # In a camera control spell the ground projection has independent contact
    # evidence. An airborne ball cannot be projected onto this plane safely.
    for span in data['control']['spans']:
        samples=[]
        for i in span['samples']:
            if i not in indices:continue
            project=transforms.get(i)
            if not project:continue
            xy=project(*detail['ball'][i][:2])
            if not xy:continue
            x,y=meters(*xy,directions[i])
            if i in direct:
                if math.dist((x,y),direct[i][:2])>4:
                    del direct[i]
                    continue
            samples.append((i,x,y))
        for j in _continuous(samples,tr['fps'],15,1.2,.52):
            i,x,y=samples[j]
            if i in direct:
                direct[i]=(*direct[i][:2],'both')
            else:direct[i]=(x,y,'camera_contact')
    return direct,transforms


def fragments(points,fps):
    """Do not propagate a checked segment or its velocity over a discontinuity."""
    start=0
    for j in range(1,len(points)):
        a,b=points[j-1],points[j]
        dt=(b[0]-a[0])/fps
        if dt<=0:raise ValueError('Unordered radar observations')
        if dt>1 or math.dist(a[1:3],b[1:3])>1.25+13*dt:
            yield points[start:j]
            start=j
    if points:yield points[start:]


def _velocity(points,j,fps,limit):
    i,x,y=points[j][:3]
    radius=.35*fps
    a=b=j
    while a>0 and i-points[a-1][0]<=radius:a-=1
    while b+1<len(points) and points[b+1][0]-i<=radius:b+=1
    if a==b:return 0.,0.,0.
    dt=(points[b][0]-points[a][0])/fps
    u,v=(points[b][1]-points[a][1])/dt,(points[b][2]-points[a][2])/dt
    speed=math.hypot(u,v)
    scale=min(1.,limit/max(.01,speed))
    return round(u*scale,2),round(v*scale,2),round(speed*scale,2)


def reconstruct(data,detail,frame_wh=(960,540)):
    """Create world frames only for the supported, lineup-bound broadcast layout."""
    from .stage3_tracker import FusedPlayer,FusedBall,TrackedWorldFrame
    tr=data.get('tracking')
    if not tr or tr.get('opening_mode') not in ('rings','colour') or not data.get('control'):return
    if (not data.get('lobby') or tr['side']!=data['lobby']['side'] or
            data.get('camera',{}).get('kit_basis') not in ('reviewed','scoreboard')):return
    live=detail['live']
    frames=tr['frames']
    fps=tr['fps']
    if (detail['match_id']!=data['match_id'] or data['control']['track_key']!=data['track_key']
            or detail['model']!=data['camera']['model'] or detail['changes']!=data['camera']['events']
            or not len(live)==len(frames)==len(detail['ball']) or tr['start']!=detail['offset']
            or fps!=detail['fps'] or not 3<=fps<=30):raise ValueError('Unbound pitch timeline')
    own=tr['side']
    candidates={p['symbol']:p for p in data.get('review_players',[]) if not p.get('tentative')}
    from .roster_evidence import unique_members
    roster={uid:p for uid,p in unique_members(data['players']).items() if p['side']==own}
    if (len(candidates)<4 or len(roster)!=11 or len(set(p['vpg_user_id'] for p in candidates.values()))!=len(candidates)
            or any(p['vpg_user_id'] not in roster for p in candidates.values())):return
    cuts=set(detail['cuts'])
    orientation=directions(tr,live,cuts)
    indices={i for i,val in enumerate(orientation) if val is not None and live[i]}
    if not indices:return
    epochs=[]
    epoch=0
    for i,flip in enumerate(orientation):
        if i in cuts or not i or flip!=orientation[i-1] or not live[i]:
            cuts.add(i)
            epoch+=1
        epochs.append(epoch)
    blocked={(i,w['symbol']) for w in data.get('disputed_tracks',[]) for i in range(w['first'],w['last']+1)}
    boxes={}
    trusted=defaultdict(set)
    for path in data.get('camera_tracks',[]):
        if not path.get('checked'):continue
        k=path['symbol']
        for j,seg,_ in path['agreements']:trusted[k,seg,epochs[j]].add(j)
        for i,x,y,h,q in path['reads']:
            if q<.75:continue
            sx,sy=frame_wh[0]/960,frame_wh[1]/540
            boxes[i,k]=((x-h*.28)*sx,(y-h)*sy,(x+h*.28)*sx,y*sy)
    groups=defaultdict(list)
    world=[]
    for i,row in enumerate(frames):
        ok=i in indices
        w=TrackedWorldFrame(i,i/fps,ok,0.,'radar' if ok else 'unavailable',1. if ok else 0.)
        world.append(w)
        if not ok:continue
        for side,points in ((own,row['team']),(1-own,row['other'])):
            if len(points)>11:continue
            keys=Counter(p[0] if side==own else p[2] for p in points)
            for point in points:
                if side==own:
                    k,x,y,seg,q=point
                    if q<.58 or (i,k) in blocked:continue
                else:
                    x,y,seg=point
                    k,q=seg,None
                if keys[k]!=1 or not (13<=x<=210 and 10<=y<=118):continue
                groups[side,k,seg,epochs[i]].append((i,*meters(x,y,orientation[i]),q))
    ids={}
    named=Counter()
    pieces=[]
    extra=0
    for tid,(key,group) in enumerate(groups.items(),1):
        kept=[group[j] for j in _continuous(group,fps,13,1.25,.36)]
        if len(kept)<3:continue
        for index,part in enumerate(fragments(kept,fps)):
            if index:extra+=1
            pieces.append((len(groups)+extra if index else tid,key,part))
    for tid,(side,k,seg,ep),kept in pieces:
        p=candidates.get(k) if side==own else None
        # A camera agreement must belong to this surviving piece.
        checks=trusted.get((k,seg,ep),())
        corroborated=p is not None and len(kept)>=3 and any(row[0] in checks for row in kept)
        if corroborated:
            uid=p['vpg_user_id']
            ids[tid]=dict(vpg_user_id=uid,role=p['role'],name=roster[uid]['name'],symbol=k,
                segment=seg,samples=[])
        for j,(i,x,y,q) in enumerate(kept):
            link=corroborated and q>=.82
            if link:
                ids[tid]['samples'].append(i)
                named[uid]+=1
            dest=(world[i].home_players,world[i].away_players)[side]
            dest.append(FusedPlayer(tid,SIDES[side],bool(p and p['role']=='GK'),round(x,2),round(y,2),
                *_velocity(kept,j,fps,12),'radar',cam_box=boxes.get((i,k)) if side==own else None,
                role_label=p['role'] if link else ''))
    ids={k:v for k,v in ids.items() if v['samples']}
    balls,transforms=_ball(data,detail,indices,epochs,orientation)
    camera_ids=_supplement(world,data,detail,indices,epochs,orientation,transforms,len(groups)+extra,frame_wh)
    by_epoch=defaultdict(list)
    for i,(x,y,source) in sorted(balls.items()):by_epoch[epochs[i]].append((i,x,y,source))
    for points in by_epoch.values():
        for j,(i,x,y,source) in enumerate(points):
            raw=detail['ball'][i]
            px=(raw[0]*frame_wh[0]/960,raw[1]*frame_wh[1]/540) if raw and source=='camera_contact' else None
            world[i].ball=FusedBall(round(x,2),round(y,2),0.,*_velocity(points,j,fps,42),px,source)
    for span in data['control']['spans']:
        for i in span['samples']:
            f=world[i]
            if not f.ball or f.ball.source not in ('both','camera_contact'):continue
            members=f.home_players if span['team']=='HOME' else f.away_players
            target=detail['contact_points'][i]
            if not target:continue
            x,y,h=target
            # Only this body, at these exact camera feet. Other markers can be closer
            # to the radar ball simply because the controller dot is hidden.
            matches=[]
            for p in members:
                if not p.cam_box:continue
                a,b,c,z=p.cam_box
                if (abs((a+c)*480/frame_wh[0]-x)<.5 and abs(z*540/frame_wh[1]-y)<.5
                        and math.dist((f.ball.x_m,f.ball.y_m),(p.x_m,p.y_m))<=3.5):
                    matches.append(p.track_id)
            if len(matches)==1:f.control_track=matches[0]
    counts=[min(len(f.home_players),len(f.away_players)) for f in world]
    n=sum(live)
    summary=dict(status='review only',match_id=data['match_id'],track_key=data['track_key'],
        live=n,oriented=len(indices),both_five=sum(v>=5 for v in counts),both_eight=sum(v>=8 for v in counts),
        both_eleven=sum(v==11 for v in counts),ball_sources=dict(Counter(v[2] for v in balls.values())),
        candidate_samples=dict(named),candidates=len(named),tracklets=len(ids),continuity_splits=extra,
        control_samples=sum(f.control_track is not None for f in world),camera_tracks=camera_ids,calibrated=len(transforms),candidate_total=sum(named.values()),home_right=True,ball_height='unknown')
    return Reconstruction(world,cuts,summary,ids,orientation)



def _supplement(world,data,detail,indices,epochs,directions,transforms,first_id,frame_wh):
    """Match reliable camera feet once. Additional bodies need an unambiguous moving track."""
    from .stage3_tracker import FusedPlayer
    fps=detail['fps']
    own=data['tracking']['side']
    raw=detail.get('feet')
    if raw is not None and len(raw)!=len(world):raise ValueError('Different camera frames')
    marked={(i,x,y,h):k for path in data.get('camera_tracks',[]) for i,x,y,h,q in path['reads'] if q>=.75
            for k in (path['symbol'],)}
    controls={i:s['team'] for s in data['control']['spans'] for i in s['samples']}
    chains=[]
    active=[]
    key=0
    for i,fr in enumerate(world):
        if i not in transforms or i not in indices:continue
        point=detail['contact_points'][i] if i in controls else None
        if raw is None:
            rows=[[*point,controls[i]]] if point else []
        else:rows=raw[i]
        project=transforms[i]
        seen={k for k,*_ in data['tracking']['frames'][i]['team']}
        active=[c for c in active if epochs[i]==epochs[c[-1][0]] and i-c[-1][0]<=.36*fps]
        candidates=[]
        for x,y,h,side in rows:
            if h<14 or h>72 or side not in SIDES:continue
            team=SIDES.index(side)
            on_ball=side==controls.get(i) and point==[x,y,h]
            k=marked.get((i,x,y,h)) if team==own else None
            if team==own and not k and not on_ball:continue
            if k in seen:continue
            pos=project(x,y)
            if not pos:continue
            xy=meters(*pos,directions[i])
            members=(fr.home_players,fr.away_players)[team]
            if len(members)>=11:continue
            distance=min((math.dist(xy,(p.x_m,p.y_m)) for p in members),default=100.)
            if distance<2.8:continue
            if not on_ball and any(math.dist(xy,(p.x_m,p.y_m))<1.6 for p in fr.home_players+fr.away_players):continue
            candidates.append((i,*xy,team,k,on_ball,x,y,h))
        # Never choose arbitrarily between two feasible associations.
        edges=defaultdict(list)
        counts=Counter()
        for j,q in enumerate(candidates):
            for m,chain in enumerate(active):
                t,u,v,side,k,*_=chain[-1]
                if q[3]!=side or k!=q[4]:continue
                if math.dist((u,v),q[1:3])<=1.2+12*(i-t)/fps:
                    edges[j].append(m)
                    counts[m]+=1
        pending=[]
        for j,q in enumerate(candidates):
            if any(j!=z and (q[4] and p[4]==q[4] or math.dist(q[1:3],p[1:3])<1.5)
                   for z,p in enumerate(candidates)):continue
            if len(edges[j])==1 and counts[edges[j][0]]==1:active[edges[j][0]].append(q)
            else:
                chain=[q]
                pending.append(chain)
                chains.append(chain)
        active.extend(pending)
    existing={(i,team):len(members) for i,f in enumerate(world)
              for team,members in enumerate((f.home_players,f.away_players))}
    counts=Counter((q[0],q[3]) for c in chains if len(c)>=3 or sum(q[5] for q in c)>=2 for q in c)
    sx,sy=frame_wh[0]/960,frame_wh[1]/540
    for chain in chains:
        if len(chain)<3 and sum(q[5] for q in chain)<2:continue
        team=chain[0][3]
        valid=[]
        for q in chain:
            i=q[0]
            members=(world[i].home_players,world[i].away_players)[team]
            if existing[i,team]+counts[i,team]<=11:valid.append(q)
        if len(valid)!=len(chain):continue
        key+=1
        for j,(i,u,v,_,k,on_ball,x,y,h) in enumerate(valid):
            members=(world[i].home_players,world[i].away_players)[team]
            members.append(FusedPlayer(first_id+key,SIDES[team],False,round(u,2),round(v,2),
                *_velocity(valid,j,fps,12),'camera_foot',
                cam_box=((x-h*.28)*sx,(y-h)*sy,(x+h*.28)*sx,y*sy)))
    return key

