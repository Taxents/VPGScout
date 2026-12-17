"""Display-only path changes between two exact saved desktop observations."""
from collections import defaultdict,Counter
import json,math,zlib
from .radar_world import meters


def export(source,data,motion):
    raw=source.read_bytes()
    world=json.loads(raw)
    tr=data['tracking']
    frames=world['frames']
    if (world['source']!=dict(match_id=data['match_id'],url='https://www.twitch.tv/videos/'+data['vod'],
        offset_s=tr['start']) or world['fps']!=tr['fps'] or tr['fps']!=6 or len(frames)!=len(tr['frames'])
        or motion.get('track_key')!=data['track_key'] or not data['track_key']
        or motion.get('analysis_eligible') is not False):raise ValueError('Different saved match')
    side=tr['side']
    name='ha'[side]
    flips=set(world['rotated_frames'])
    cuts=set(motion['boundaries'])
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    samples=defaultdict(dict)
    paths=defaultdict(list)
    for i,f in enumerate(frames):
        if abs(f['t']-i/6)>.002:raise ValueError('Frame timing mismatch')
        if not f['vis'] or f.get('cut') or ((i in flips)!=((i-1) in flips)):cuts.add(i)
        if not f['vis']:continue
        originals=tr['frames'][i]['team']
        changes={p[0]:p for p in motion.get('replacements',{}).get(i,[])}
        rows=originals+motion['fills'].get(i,{}).get('team',[])
        multiplicity=Counter(p[0] for p in rows)
        for p in rows:
            k,x,y,seg,q=p
            if (i,k) in blocked or multiplicity[k]!=1:continue
            corrected=changes.get(k,p)
            xy=meters(*corrected[1:3],i in flips)
            samples[k,seg][i]=[round(v,3) for v in xy]
            if not q or k in changes:continue
            # The worker may omit isolated measurements, so match by exact exported coordinates.
            hits=[r for r in f[name] if math.dist(r[1:3],xy)<.012]
            if len(hits)==1:paths[k,seg,hits[0][0]].append(i)
    spans=[]
    for (k,seg,tid),times in paths.items():
        path=samples[k,seg]
        for a,b in zip(times,times[1:]):
            if not 1<b-a<=48 or any(i in cuts for i in range(a+1,b+1)):continue
            if any(i not in path for i in range(a,b+1)):continue
            points=[path[i] for i in range(a,b+1)]
            if any(math.dist(u,v)>3.08 for u,v in zip(points,points[1:])):continue
            replaced=[]
            for i in range(a+1,b):
                present=[r for r in frames[i][name] if r[0]==tid]
                if not present:continue
                if len(present)!=1 or not any(p[0]==k and p[3]==seg for p in
                    motion.get('replacements',{}).get(i,[])):break
                replaced.append(i)
            else:
                spans.append(dict(id=tid,start=a,points=points,replaced=replaced))
    # A supported change of tracker ID is a one-frame playback link only.
    anchors={(k,seg,t):tid for (k,seg,tid),times in paths.items() for t in times}
    limits={}
    names=defaultdict(set)
    for i,f in enumerate(frames):
        for tid,x,y,gk,username,*_ in f[name]:
            limits.setdefault(tid,[i,i])[1]=i
            if username:names[tid].add(username)
    for span in motion['spans']:
        camera=span.get('method')=='camera marker path' or span.get('camera_match')
        disc=span.get('method')=='disc motion' and len(span['ticks'])>=max(4,.75*(span['right']-span['left']-1))
        if span.get('method')=='colour peaks' and len(span.get('colour_checks',()))>=2:disc=True
        blackout=span.get('method')=='camera during radar loss' and len(span.get('marked',[]))>=2
        if not camera and not disc and not blackout and not (span.get('method')=='paired radar' and span.get('marker_witness')):continue
        k,seg=span['key']
        a,b=span['left'],span['right']
        end=span['end_segment']
        if end==seg or not 1<b-a<=48:continue
        first=anchors.get((k,seg,a))
        last=anchors.get((k,end,b))
        rejoin=None
        if first is not None and last is None and span.get('method')=='sensor handoff':
            support=set(span.get('following',[]))
            # Up to one second in the same segment, bounded by the first
            # exact desktop observation. Never cross an intervening track.
            for j in range(b+1,min(b+7,len(frames))):
                if j in cuts or j not in samples[k,end]:break
                if (k,end,j) not in anchors:continue
                if (b in support and j in support and j-a<=48 and
                    len(support.intersection(range(b,j+1)))>=.75*(j-b+1) and
                    all(len(frames[t][name])<11 and all(math.dist(p[1:3],samples[k,end][t])>=2.1
                        for p in frames[t][name]) for t in range(b,j))):
                    last=anchors[k,end,j]
                    rejoin=b
                    b=j
                break
        if first is None or last is None or first==last:continue
        # A colour-only display link must not carry a name onto an anonymous track.
        if not camera and names[first]!=names[last]:continue
        if limits[first][1]!=a or limits[last][0]!=b or len(names[first]|names[last])>1:continue
        if any(t in cuts for t in range(a+1,b+1)):continue
        stop=b if rejoin is None else rejoin
        if any(t not in samples[k,seg] for t in range(a,stop)):continue
        points=[samples[k,seg][i] for i in range(a,stop)]+[samples[k,end][i] for i in range(stop,b+1)]
        if any(math.dist(u,v)>3.08 for u,v in zip(points,points[1:])):continue
        # The renderer can absorb an existing anonymous fragment on camera-confirmed
        # links. A second reading of the same HUD cannot override that observation.
        if not camera and any(len(frames[i][name])>=11 or
                any(math.dist(p[1:3],points[i-a])<2.1 for p in frames[i][name])
                for i in range(a+1,b)):continue
        spans.append(dict(id=first,end_id=last,start=a,points=points,replaced=[]))
    # A short paired path may terminate on a reading absent from the saved
    # world. Only step back to an exact anchor through uninterrupted camera
    # support in the very same segment. Keep the joint evidence independent.
    previous={}
    for s in motion['spans']:
        if s.get('method')!='paired radar' or not s.get('camera_match'):continue
        k,seg=s['key']
        a,b=s['left'],s['right']
        if (s['end_segment']==seg and 2<=b-a<=6 and
            set(range(a+1,b))<=set(s['camera_match']) and
            not any(i in cuts or (k,seg,i) in anchors for i in range(a+1,b+1))):
            previous[k,seg,b]=a
    joint=[]
    for span in motion['spans']:
        sparse=span.get('method')=='sparse colour motion'
        if span.get('method')=='ball icon occlusion':
            if len(span['marked'])<3 or len(span['ticks'])!=2:continue
            sparse=True
        elif span.get('method')=='camera and disc centres':
            if len(span['marked'])<4 or len(span['ticks'])<4:continue
            sparse=True
        elif span.get('method')=='camera curve':
            if len(span['marked'])<4 or len(span['ticks'])<2:continue
            sparse=True
        elif sparse:
            if len(span.get('camera_checks',[]))<3 or len(span.get('regular',[]))<2:continue
        elif span.get('method') not in ('joint camera radar','kickoff rings','paired radar edge'):continue
        k,seg=span['key']
        a,b=span['left'],span['right']
        if not 3<=b-a<=90 or any(i in cuts for i in range(a+1,b+1)):continue
        left=sparse or span['first_fill']==a+1
        right=sparse or span['last_fill']==b-1
        if not (left or right):continue
        end=span['end_segment']
        if not sparse and left and right and (k,seg,a) in previous:
            a=previous[k,seg,a]
            if b-a>90:continue
        first=anchors.get((k,seg,a)) if left else None
        last=anchors.get((k,end,b)) if right else None
        if (left and first is None) or (right and last is None):continue
        if first is not None and (limits[first][1]!=a or len(names[first])>1):continue
        if last is not None and (limits[last][0]!=b or len(names[last])>1):continue
        if left and right and len(names[first]|names[last])>1:continue
        if sparse and names[first]!=names[last]:
            # Keep the entire fill on the anonymous starting ID. The known
            # returning ID is used only at its measured endpoint.
            if (span.get('method')!='camera and disc centres' or names[first]
                    or len(span['marked'])<.6*(b-a-1) or len(span['ticks'])<.4*(b-a-1)):continue
        edge=span.get('method')=='paired radar edge'
        if edge and (left==right or len(span['ticks'])<max(3,.8*(b-a))):continue
        agreement=sorted(set(span['ticks'] if edge else span['marked']))
        if len(agreement)<2 or any(t<a or t>b for t in agreement):continue
        if not left and agreement[0]!=a or not right and agreement[-1]!=b:continue
        points=[samples[k,end if i==b else seg].get(i) for i in range(a,b+1)]
        if None in points or any(math.dist(u,v)>3.08 for u,v in zip(points,points[1:])):continue
        if edge:
            # A camera fragment may straddle the open end. Keep it intact
            # and resume only at a paired observation after it has ended.
            while len(points)>=4:
                i=a if not left else b
                nearby=[r for r in frames[i][name] if math.dist(r[1:3],points[i-a])<1.6]
                if not nearby:break
                if len(nearby)!=1:break
                tid=nearby[0][0]
                lo,hi=limits[tid]
                if (tid not in frames[i].get('camera_tracks',[]) or names[tid] or nearby[0][3]
                        or math.dist(nearby[0][1:3],points[i-a])>=1
                        or not (lo<a if not left else hi>b)):break
                if not left:
                    a+=1
                    points=points[1:]
                else:
                    b-=1
                    points=points[:-1]
                agreement=[t for t in agreement if a<=t<=b]
            if (len(points)<4 or len(agreement)<max(3,.8*(b-a))
                    or not left and agreement[0]!=a or not right and agreement[-1]!=b):continue
        item=dict(start=a,first=first,last=last,points=points,agreement=agreement)
        if span.get('method')=='ball icon occlusion' and names[first] and len(agreement)>=3:
            # Only a complete, isolated pair of anonymous camera observations.
            near=defaultdict(list)
            for i in range(a+1,b):
                for tid,x,y,gk,username,*_ in frames[i][name]:
                    if (not gk and not username and tid in frames[i].get('camera_tracks',[])
                            and math.dist((x,y),points[i-a])<.6):
                        near[tid].append(i)
            pairs=[tid for tid,ts in near.items() if len(ts)==2 and ts[1]==ts[0]+1
                   and limits[tid]==ts and not names[tid]]
            if len(pairs)==1:item['camera_pair']=pairs[0]
        # A camera fragment may end in a single missing sample immediately
        # after the return. Require both named tracks and a second exact fix.
        if (span.get('method')=='camera curve' and names[first] and b+2<len(frames)
                and anchors.get((k,end,b+2))==last and b+1 in samples[k,end]
                and b+1 not in cuts and b+2 not in cuts):
            item['follow']=samples[k,end][b+1]
        joint.append(item)
    # The world may already contain independently observed camera contacts.
    # Preserve these and export only holes with a continuous display path.
    balls={}
    for i,f in enumerate(frames):
        if i in cuts or f.get('b') or not f['vis']:continue
        point=motion.get('ball_conflicts',{}).get(i) or motion['fills'].get(i,{}).get('ball')
        if point:balls[i]=[round(v,3) for v in meters(*point,i in flips)]
    return dict(schema=1,joint=joint,balls=sorted(balls.items()),ball_stops=motion.get('ball_stops',[]),run=world['run_id'],source_crc=zlib.crc32(raw),side=side,
                count=len(frames),cuts=sorted(cuts),spans=spans)


def save_cache(source,data,motion,root):
    result=export(source,data,motion)
    if result['run']!=source.parent.name:raise ValueError('Run name mismatch')
    root.mkdir(exist_ok=True,parents=True)
    file=root/(result['run']+'.json')
    tmp=file.with_suffix('.partial')
    tmp.write_text(json.dumps(result,separators=(',',':'),allow_nan=False),encoding='utf8')
    tmp.replace(file)
    return result


def paired_playback(data,live,rows,detail=None,witness=None,interleaved=None,colour_peaks=None):
    """Add the 12 Hz playback layer only after all match evidence is complete."""
    from copy import deepcopy
    from .trajectory import proposals,merge
    tr=data['tracking']
    baseline=data.get('motion')
    if (not baseline or baseline.get('analysis_eligible') is not False or
        not data.get('track_key') or baseline.get('track_key')!=data['track_key']
        or not rows or len(rows)!=2*len(tr['frames']) or tr['fps']!=6
        or len(live)!=len(tr['frames']) or 'marker_conflicts' in baseline):return
    blocked={(i,p['symbol']) for p in data.get('disputed_tracks',[]) for i in range(p['first'],p['last']+1)}
    layer=deepcopy(baseline)
    offers=proposals(tr,rows,dict(live=live),layer,blocked)
    kept=merge(tr,layer,offers)
    layer['paired_windows']=len(kept)
    camera_marks={}
    if detail and detail.get('feet') and detail.get('body_marks'):
        from .cross_view_motion import add_camera
        add_camera(data,detail,rows,layer,blocked,camera_marks=camera_marks,temporal=interleaved)
    if interleaved is not None:
        from .interleaved_radar import refine
        try:refine(tr,layer,rows,interleaved,live,blocked,camera_marks=camera_marks)
        except (ValueError,TypeError,IndexError) as error:
            layer['witness_error']=type(error).__name__
    elif witness is not None and len(witness)==len(live):
        from .marker_witness import refine
        try:refine(tr,layer,rows,witness,live,blocked)
        except (ValueError,TypeError,IndexError) as error:
            layer['witness_error']=type(error).__name__
    if (detail and detail.get('feet') and detail.get('body_marks') and layer.get('camera_windows') is not None
            and 'red_opponents' not in data.get('summary',{}) and tr['side'] in (0,1)):
        if interleaved is not None and camera_marks and 'witness_error' not in layer:
            from .marker_witness import timing
            from .camera_curve import recover as curves
            scores=timing(tr,[v[:,:8] for v in interleaved[1::2]])
            curves(tr,layer,live,blocked,camera_marks,interleaved,scores)
            from .icon_occlusion import recover as icons
            icons(tr,layer,live,blocked,camera_marks,interleaved,scores)
            from .centre_curve import recover as centres
            centres(tr,layer,live,blocked,camera_marks,rows,interleaved,scores)
        from .hud_blackout import recover
        recover(tr,detail,rows,layer,blocked)
        if interleaved is not None and 'witness_error' not in layer:
            if camera_marks:
                from .partial_joint import recover as partial
                partial(tr,layer,live,blocked,camera_marks,rows,interleaved,scores)
                from .radar_edge import recover as edges
                edges(tr,layer,live,blocked,camera_marks,rows,interleaved,scores)
            if colour_peaks is not None and camera_marks:
                from .colour_paths import recover as colours
                colours(tr,layer,live,blocked,colour_peaks,camera_marks,interleaved,scores)
            from .replay_gaps import audit
            layer['unresolved']=audit(tr,layer,live,blocked,interleaved)
    if tr.get('opening_mode')=='rings':
        from .opening_motion import recover
        recover(tr,layer,rows,live,blocked)
    data['motion']=layer
    return layer


def stage_preview(source,data):
    layer=data.get('motion') or {}
    if not layer.get('paired_windows') and not layer.get('camera_windows'):return
    result=export(source,data,layer)
    if not (result['spans'] or result['joint']) or result['run']!=source.parent.name:return
    file=source.with_name('playback.json')
    tmp=file.with_suffix('.partial')
    tmp.write_text(json.dumps(result,separators=(',',':'),allow_nan=False),encoding='utf8')
    tmp.replace(file)
    return len(result['spans'])+len(result['joint'])

