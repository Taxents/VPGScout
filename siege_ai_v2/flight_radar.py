"""Recover the ground location of a moving ball from off-cycle HUD readings.
A raised ball can project far above its pitch location on the main camera.
"""
from collections import defaultdict
from .replay_motion import distance,between


def peaks(row):
    # Positive red contrast against both green and blue separates the orange
    # cross from the blue-white detail of a moving shirt under the HUD.
    found=[]
    for p in row.tolist():
        x,y,c,o,b,h,k,q,_,_,blue,green,red=p
        if red-blue<6 or red-green<2 or red<132:continue
        if b>=90 or k==8 and q>=100 and red-blue>=10 and red-green>=5:
            found.append((x,y,b))
    return found


def proposals(primary,temporal,view,blocked):
    # Timebase 24 Hz, with the regular six-Hz sample omitted entirely.
    pool={}
    for i in range(len(primary)//2):
        if i in blocked:continue
        pool[4*i-2]=peaks(primary[2*i])
        pool[4*i-1]=peaks(temporal[2*i])
        pool[4*i+1]=peaks(temporal[2*i+1])
    options=defaultdict(list)
    for i in range(1,len(primary)//2-1):
        if i in blocked or i+1 in blocked:continue
        camera=view.get(i)
        def points(step):
            for dt in (1,2,3):
                for p in pool.get(4*i+step*dt,()):
                    yield dt,p
        left,right=list(points(-1)),list(points(1))
        for u,a in left:
            for v,b in right:
                if distance(a,b)>1.1+1.6*(u+v):continue
                xy=between(a[:2],b[:2],u/(u+v))
                if camera:
                    dx,dy=(xy[0]-camera[0])*105/194,(xy[1]-camera[1])*68/106
                    if abs(dx)>2.6 or not -1.7<=dy<=42:continue
                    ground=abs(dy)<=1.8
                else:ground=False
                # A non-ball orange circle can only help on a ground pass.
                if (not ground and min(a[2],b[2])<110) or max(a[2],b[2])<145:continue
                if not ground and max(a[2],b[2])<190:continue
                if (not camera and min(a[2],b[2])<180):continue
                strength=(a[2]+b[2])/255-.22*(u+v)
                options[i].append((strength,xy,ground,4*i-u,4*i+v))
    accepted={}
    for i,opts in options.items():
        best=max(opts,key=lambda p:p[0])
        if any(other[0]>=best[0]-.45 and distance(best[1],other[1])>1.8 for other in opts):continue
        accepted[i]=best
    return accepted


def path_checks(proposed,view,blocked):
    # A passage needs camera support and several positions, with no abrupt
    # reversal. On lofted passes the radar remains the source of both axes.
    accepted={}
    for a in sorted(proposed):
        seq=[a]
        for j in range(a+1,a+7):
            if j in blocked:break
            if j not in proposed:continue
            i=seq[-1]
            if j-i>2:break
            p,q=proposed[i][1],proposed[j][1]
            if distance(p,q)>1.1+6.33*(j-i):break
            if len(seq)>=2:
                h=seq[-2]
                if distance(p,between(proposed[h][1],q,(i-h)/(j-h)))>1.45:break
            seq.append(j)
            if len(seq)<3 or sum(t in view for t in seq)<2:continue
            if len({tick for t in seq for tick in proposed[t][3:]})<5:continue
            elevated=[t for t in seq if not proposed[t][2] and t in view]
            if elevated:
                if distance(proposed[a][1],q)<3.5:continue
                if len(elevated)==1 and len(seq)<4:continue
            for t in seq:accepted[t]=proposed[t]
    return accepted

def airborne(paths,view,blocked):
    """Require a coherent moving radar path below the projected camera ball.
    The displacement is evidence against contact, never a ball height estimate.
    """
    result={}
    for i in sorted(paths):
        window=range(i,i+3)
        if any(j in blocked or j not in paths or j not in view for j in window):continue
        pos=[paths[j][1] for j in window]
        shift=[(paths[j][1][1]-view[j][1])*68/106 for j in window]
        if min(shift)<4 or max(shift)-min(shift)>9:continue
        if max(abs(paths[j][1][0]-view[j][0])*105/194 for j in window)>2.35:continue
        if max(distance(pos[j],pos[j+1]) for j in (0,1))>7.35:continue
        if distance(pos[0],pos[2])<3 or distance(pos[1],between(pos[0],pos[2],.5))>1.3:continue
        for j,h in zip(window,shift):
            result[j]=dict(sample=j,radar=paths[j][1],projection=[round(float(v),3) for v in view[j]],
                           separation_m=round(h,2),ticks=list(paths[j][3:]))
    return result


def guard_contacts(path,players,fps,live,cuts,radar):
    """Use a direct camera fit to the other team's dots before decoding touches."""
    if not radar or fps!=6:return {}
    symbols,side=radar
    if not symbols or symbols.get('red_applied') or side not in (0,1) or symbols.get('layout','circles')!='circles':return {}
    primary,temporal=symbols.get('paired'),symbols.get('interleaved')
    if not primary or not temporal or len(primary)!=len(temporal) or len(primary)!=2*len(path):return {}
    import numpy as np
    from .anonymous_projection import calibrate,rectify
    blocked=set(cuts)|{i for i,v in enumerate(live) if not v}
    other=('AWAY','HOME')[side]
    view={}
    for i,ball in enumerate(path):
        if i in blocked or not ball or ball[2]<.65:continue
        bodies=np.array([[x,y] for x,y,h,s in players[i] if s==other],float).reshape(-1,2)
        row=primary[2*i+1]
        fit=calibrate(bodies,row[row[:,3]>=180,:2].astype(float))
        if not fit or fit['mean']>1.45:continue
        xy=rectify(np.array([ball[:2]],float),fit['lens'],fit['ratio'])[0]*fit['scale']+fit['origin']
        if 13<=xy[0]<=210 and 10<=xy[1]<=118 and min(distance(xy,v) for v in fit['anchors'])<24:
            view[i]=xy.tolist()
    paths=path_checks(proposals(primary,temporal,view,blocked),view,blocked)
    return airborne(paths,view,blocked)


def disputed_jumps(layer,frames,paths,view,blocked):
    """Quarantine unsupported radar readings on physically implausible edges."""
    conflicts=layer.setdefault('ball_conflicts',{})
    known={i:p for i,f in enumerate(frames) if i not in blocked and
           (p:=conflicts.get(i) or f['ball'] or layer['fills'].get(i,{}).get('ball'))}
    suspects=set()
    for i,p in known.items():
        if not frames[i]['ball'] or i in conflicts:continue
        near=[j for j in (i-1,i+1) if j in known]
        if not near:
            # Even without a second HUD reading, three consecutive camera
            # projections can rule out an isolated dot far across the field.
            window=range(i-1,i+2)
            if (all(j in view and j not in blocked and abs(view[j][0]-p[0])*105/194>6+7*abs(j-i)
                    for j in window) and all(distance(view[j],view[j+1])<=7.35 for j in (i-1,i))):
                suspects.add(i)
            continue
        if any(distance(p,known[j])<=7.5 for j in near):continue
        def contradicted(t):
            c=view.get(t)
            return c is not None and (abs(c[0]-p[0])*105/194>5+7*abs(t-i)
                or (c[1]-p[1])*68/106>4+7*abs(t-i))
        # Where the camera loses the ball require either two neighbouring
        # projections or a supported alternative on the same continuous play.
        flank=[j for j in (i-2,i-1,i+1,i+2) if 0<=j<len(frames)
               and not any(k in blocked for k in range(min(i,j),max(i,j)+1))]
        if (contradicted(i) or i not in view and
            (sum(map(contradicted,flank))>=2 or any(j in paths and
             distance(paths[j][1],known[j])<1.5 for j in near))):
            suspects.add(i)
    trusted={i:p for i,p in known.items() if i not in suspects}
    replace={}
    for i in suspects:
        if i not in paths:continue
        xy=paths[i][1]
        if distance(xy,known[i])<5:continue
        adjacent=[j for j in (i-1,i+1) if j in trusted]
        if not adjacent and i not in view:continue
        if all(distance(xy,trusted[j])<=7.35 for j in adjacent):replace[i]=xy
    for i,xy in replace.items():
        if any(j in replace and distance(xy,replace[j])>7.35 for j in (i-1,i+1)):continue
        conflicts[i]=xy
    layer['flight_disputes']={i:dict(raw=known[i],ticks=list(paths[i][3:])) for i in sorted(suspects) if i in conflicts}
    layer['withheld_ball_jumps']={i:known[i] for i in sorted(suspects) if i not in conflicts}


def recover(layer,frames,paths,blocked):
    """Fill display gaps only, excluding isolated flashes and discontinuities."""
    hidden=layer.get("withheld_ball_jumps",{})
    current={i:p for i,f in enumerate(frames) if i not in hidden and
             (p:=layer.get('ball_conflicts',{}).get(i) or f['ball'] or layer['fills'].get(i,{}).get('ball'))}
    added={}
    for i,(_,xy,ground,l,r) in paths.items():
        if i in hidden or i in current or i in blocked:continue
        if any(j in current and j not in blocked and distance(current[j],xy)>7.35 for j in (i-1,i+1)):continue
        added[i]=xy
    # Incompatible trajectories are rejected jointly, independent of order.
    conflict=set()
    for i,p in added.items():
        if i+1 in added and distance(p,added[i+1])>7.35:conflict.update((i,i+1))
    for i in conflict:del added[i]
    for i in sorted(added):
        if i not in added or i-1 in added:continue
        j=i+1
        while j in added:j+=1
        if j-i<4 and (i-1 not in current or i-1 in blocked) and (j not in current or j in blocked):
            for k in range(i,j):del added[k]
    for i,p in added.items():
        _,_,ground,l,r=paths[i]
        layer['fills'].setdefault(i,dict(team=[],other=[]))['ball']=p
        layer['spans'].append(dict(kind='ball',key=0,left=i,right=i,method='staggered ball',
                                   ticks=[l,r],hz=24,flank_checked=True,ground_match=ground))
    layer['counts']['ball']=layer['counts'].get('ball',0)+len(added)
    hidden_flashes=layer.get('withheld_ball_flashes',{})
    layer['recovered_ball_flashes']={i:hidden_flashes.pop(i) for i in added if i in hidden_flashes}
    layer['staggered_ball_samples']=len(added)
    return added


def supplement(data,detail,primary,temporal,other,layer):
    from .paired_ball import views
    from .ball_timeline import boundaries_for
    if 'red_opponents' in data.get('summary',{}):return {}
    tr=data['tracking']
    if (len(temporal)!=len(primary) or len(primary)!=2*len(tr['frames']) or
        detail['model']!=data['camera']['model'] or detail['match_id']!=data['match_id'] or
        tr['fps']!=6 or detail['fps']!=6 or tr['start']!=detail['offset'] or
        not data['track_key'] or layer.get('track_key')!=data['track_key'] or
        layer.get('analysis_eligible') is not False or 'staggered_ball_samples' in layer):
        raise ValueError('Different ball timeline')
    view=views(data,detail,other)
    blocked=boundaries_for(detail)|set(layer['boundaries'])
    paths=path_checks(proposals(primary,temporal,view,blocked),view,blocked)
    layer['flight_checks']={p['sample']:p for p in detail.get('flight_checks',[])}
    # A stoppage forbids inventing motion. It does not make a radar jump
    # credible. Keep shot and visibility boundaries for the rejection pass.
    hard=set(detail['cuts'])|set(layer['boundaries'])|{i for i,v in enumerate(detail['live']) if not v}
    disputed_jumps(layer,tr['frames'],paths,view,hard)
    return recover(layer,tr['frames'],paths,blocked)
