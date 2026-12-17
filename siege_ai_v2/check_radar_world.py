"""Audit radar geometry on a complete worker output, using later, withheld marker observations."""
import json,math
from collections import Counter
from pathlib import Path
from .baseline import LAB,save
from .ball_data import read
from .check_projection import stats
from .camera_pitch import aligned,calibration,transform
from .radar_world import reconstruct,meters
from .radar_route import quality
from .check_control import audit


def geometry(data,d):
    paired=aligned(data)
    model=calibration(data,paired)
    if not model:raise ValueError('Missing broadcast calibration')
    errors=[]
    contact=[]
    by_count={2:[],3:[],4:[]}
    held={i for s in data['control']['spans'] for i in s['samples']}
    frames=data['tracking']['frames']
    for i,points in paired.items():
        if i<=model['last']:continue
        for j,(x,y,u,v,k) in enumerate(points):
            peers=points[:j]+points[j+1:]
            if any(other[-1]==k for other in peers):raise ValueError('Tested colour in calibration')
            fn=transform(peers,model)
            estimate=fn(x,y) if fn else None
            if estimate and 13<=u<=210 and 10<=v<=118:
                error=math.dist(meters(u,v),meters(*estimate))
                errors.append(error)
                by_count[min(4,len(peers))].append(error)
        if i in held and frames[i].get('ball'):
            fn=transform(points,model)
            xy=fn(*d['ball'][i][:2]) if fn else None
            if xy:contact.append(math.dist(meters(*xy),meters(*frames[i]['ball'])))
    return dict(model=model,feet=stats(errors),by_anchors={k:stats(e) for k,e in by_count.items()},
                on_ball=stats(contact),units='metres on a 105x68 pitch relative to visible radar, same fixture')


def run():
    info=read('radar-worker.json')
    folder='radar-worker/'+info['run_id']
    d=read(folder+'/camera-control.json')
    text=(LAB/folder/'lineup.html').read_text(encoding='utf8')
    data=json.JSONDecoder().raw_decode(text.split('const data=',1)[1])[0]
    world=read(folder+'/match_analysis.json')
    result=reconstruct(data,d,(1280,720))
    if not quality(result) or info['status']!='REVIEW' or any(info['outputs'].values()):
        raise ValueError('Unverified route')
    if (world['source']['match_id']!=data['match_id'] or world['source']['offset_s']!=d['offset']
            or world['coverage']['verified'] or world['fps']!=d['fps']):raise ValueError('Unbound run')
    if data['control']!=read(folder+'/lineup-control.json'):raise ValueError('Different control ledger')
    old=read('sequence-worker.json')
    base=read('sequence-worker/'+old['run_id']+'/match_analysis.json')
    if world['source']!=base['source'] or world['fps']!=base['fps']:raise ValueError('Other broadcast')
    counts=Counter()
    tr=data['tracking']
    raw_ids={p['vpg_user_id'] for p in data['review_players'] if not p.get('tentative')}
    name_by_id={p['uid']:p['name'] for p in data['players']}
    named={}
    for t,p in world['candidate_tracks'].items():
        if p['vpg_user_id'] not in raw_ids or name_by_id[p['vpg_user_id']]!=p['name']:raise ValueError('Invalid player')
        for i in p['samples']:
            named[i,int(t)]=p
    for i,(f,wf,ref) in enumerate(zip(world['frames'],result.frames,base['frames'],strict=True)):
        if abs(i/d['fps']-f['t'])>.002 or f['t']!=ref['t']:raise ValueError('Timebase')
        if not d['live'][i] and (f['h'] or f['a'] or f['b']):raise ValueError('Ineligible frame')
        if f['vis']!=wf.is_live:raise ValueError('Orientation coverage drift')
        if d['live'][i]:
            for n in (5,8,11):
                counts['previous_'+str(n)]+=min(len(ref['h']),len(ref['a']))>=n
                counts['new_'+str(n)]+=min(len(f['h']),len(f['a']))>=n
        users=set()
        seen=set()
        for key,players in [('a',wf.away_players),('h',wf.home_players)]:
            if len(f[key])>11:raise ValueError('Too many bodies')
            for (tid,x,y,gk,username,role),p in zip(f[key],players,strict=True):
                if tid in seen or not 0<=x<=105 or not 0<=y<=68:raise ValueError('Bad geometry')
                if (tid,x,y)!=(p.track_id,p.x_m,p.y_m):raise ValueError('Replay drift')
                seen.add(tid)
                if username:
                    who=named[i,tid]
                    uid=who['vpg_user_id']
                    if uid in users or username!=who['name']+' ?' or role!=who['role']:raise ValueError('Name mismatch')
                    if key!='ha'[tr['side']] or p.source!='radar':raise ValueError('Untrusted name')
                    users.add(uid)
                    dots=[q for q in tr['frames'][i]['team'] if q[0]==who['symbol'] and q[3]==who['segment'] and q[4]>=.82]
                    if len(dots)!=1 or math.dist(meters(*dots[0][1:3],result.orientation[i]),(x,y))>.01:
                        raise ValueError('Moved a radar dot')
                    counts['named_samples']+=1
    if counts['named_samples']!=len(named):raise ValueError('Missing link')
    supported={e['event'] for e in data['control']['events'] if not e['reason'] or e.get('sequence')}
    for action in ('POSSESSION_WON','POSSESSION_LOST'):
        ids=[e['control_event'] for e in world['events'] if e['action']==action]
        if len(set(ids))!=len(ids) or set(ids)!=supported:raise ValueError('Unpaired control')
    out=dict(coverage=counts,live=sum(d['live']),geometry=geometry(data,d),world=result.summary,
             worker_s=info['wall_s'],previous_s=old['wall_s'],changes=len(supported),
             event_counts=Counter(e['action'] for e in world['events']),method='Development replay. No independent ground truth.')
    save(LAB/'radar-world-audit.json',out)
    print(out)


if __name__=='__main__':run()

