"""Recover moving ball fragments in radar-only trials without promoting blind tails."""
from collections import Counter
import json
from pathlib import Path
import numpy as np
from .baseline import LAB
from .radar_arcs import fragments
from .continuous_replay import shots
from .path_completion import gaps
from .replay_motion import distance,between


def load(d):
    # Detector captures are fixed to a broadcast window and sample rate.
    file,key={1664581:('solo-stream','points'),1654168:('holdout-1654168','raw'),
              1654206:('disc-holdout','synth')}[d['id']]
    with np.load(LAB/(file+'.npz')) as raw:
        if (str(raw['vod']),int(raw['start']),int(raw['hz']))!=(d['vod'],d['start'],6):
            raise ValueError('Wrong detector capture')
        if 'mid' in raw and int(raw['mid'])!=d['id']:raise ValueError('Wrong fixture')
        offsets=raw['offsets' if key=='points' else key+'_offsets']
        points=raw[key]
        if offsets[0] or offsets[-1]!=len(points) or np.any(np.diff(offsets)<0):
            raise ValueError('Invalid offsets')
        scans=np.split(points,offsets[1:-1])
    if len(scans)+1==len(d['frames']) and not d['frames'][-1]['live']:
        scans.append(points[:0])
    if len(scans)!=len(d['frames']):raise ValueError('Length mismatch')
    return scans


def proposals(rows,live,cuts,known):
    triples=set()
    found=fragments(rows,live,cuts,known,triples=triples)
    paths={}
    for times in sorted(triples):
        obs={t:(known[t] if known[t] is not None else found[t][0]) for t in times}
        if any(not live[t] or (t>times[0] and t in cuts) for t in range(times[0],times[-1]+1)):
            continue
        for a,b in zip(times,times[1:]):
            for i in range(a,b+1):
                if known[i] is not None:continue
                p=between(obs[a],obs[b],(i-a)/(b-a))
                paths.setdefault(i,[]).append((min(i-a,b-i),p,times))
    # Competing paths must agree, including between detector ticks.
    for i,options in sorted(paths.items()):
        gap,p,times=min(options)
        if all(distance(p,q)<=1.6 for _,q,_ in options):
            yield i,p,times,gap


def plan(frames,rows):
    live=[f['live'] for f in frames]
    cuts={i for i,f in enumerate(frames) if f['cut']}
    known=[f['ball'][:2] if f['live'] and f['ball'][2]==1 else None for f in frames]
    offers={i:(p,times,gap) for i,p,times,gap in proposals(rows,live,cuts,known)}
    for lo,hi in shots(frames,True):
        for a,b in gaps(lo,hi,lambda i:frames[i]['ball'][2]==7):
            if not any(i in offers for i in range(a,b)):continue
            anchors={t:frames[t]['ball'][:2] for t in (a-1,b) if lo<=t<hi}
            valid={}
            for i in range(a,b):
                if i not in offers:continue
                p,times,gap=offers[i]
                # Do not let a fragment override a neighbouring observed or
                # supported position, or reach it at implausible speed.
                if any(distance(p,q)>6.8*abs(i-t) for t,q in anchors.items()):continue
                valid[i]=p
            if not valid:continue
            nodes=sorted({**anchors,**valid}.items())
            if any(distance(p,q)>6.8*(j-i) for (i,p),(j,q) in zip(nodes,nodes[1:])):continue
            # Keep all other samples weak. Join only between real constraints
            # or hold the outermost point when one end is outside the shot.
            ts,positions=zip(*nodes)
            path=np.column_stack([np.interp(np.arange(a,b),ts,v) for v in zip(*positions)])
            for t,xy in enumerate(path,a):
                if t in valid:
                    _,times,gap=offers[t]
                    yield t,xy.round(3).tolist(),list(times),gap
                else:yield t,xy.round(3).tolist(),[],None


def recover(d,rows):
    if d.get('sensor_mode')!='radar' or d.get('state_hz'):raise ValueError('Radar controls only')
    fs=d['frames']
    if any('radar_prior' in f for f in fs):raise ValueError('Already reconstructed')
    stats=Counter()
    for i,p,times,gap in list(plan(fs,rows)):
        f=fs[i]
        if f['ball'][2]!=7:raise ValueError('Cannot replace supported ball')
        f['radar_prior']=[f['ball'],f['supports']['ball']]
        f['supports']=dict(f['supports'])
        f['ball']=[*p,6 if times else 7]
        if times:
            f['supports']['ball']=times
            f['radar_fragment']=times
            stats['interpolated' if gap else 'peak_estimates']+=1
        else:stats['weak_guides']+=1
    from .radar_players import recover as players
    stats.update(players(fs,rows))
    return stats


def verify(d,control,rows):
    if len(d['frames'])!=len(control['frames']):raise ValueError('Different windows')
    replay=dict(control,frames=[f.copy() for f in control['frames']])
    stats=recover(replay,rows)
    if replay!=d:raise ValueError('Radar reconstruction does not reproduce')
    return stats


def masked(frames,rows):
    """Keep every third scan, dropping all ball anchors and derived paths."""
    live=[f['live'] for f in frames]
    cuts={i for i,f in enumerate(frames) if f['cut']}
    obs=[f['ball'][:2] if f['live'] and f['ball'][2]==1 else None for f in frames]
    scores={}
    for phase in range(3):
        trial=[r if (i-phase)%3==0 else r[:0] for i,r in enumerate(rows)]
        for i,p,times,gap in proposals(trial,live,cuts,[None]*len(frames)):
            if obs[i] and (i-phase)%3:
                scores.setdefault(i,[]).append(distance(p,obs[i]))
    errors=[e for group in scores.values() for e in group]
    return dict(unique=len(scores),predictions=len(errors),over_3m=sum(e>3 for e in errors),
                percentiles=np.percentile(errors,[50,90,95,100]).round(4).tolist() if errors else [])


def evaluate(base,target,name):
    from .fixture_trials import score
    from .revision import publish,encode
    from .check_continuous_replay import audit
    control=json.loads((base/name/'timeline.json').read_bytes())
    rows=load(control)
    d=dict(control,frames=[f.copy() for f in control['frames']])
    recover(d,rows)
    stats=verify(d,control,rows)
    observed=audit(control['frames'],control['frames'])
    old=score(control['frames'])
    new=score(d['frames'])
    if (new['motion']['overlap']>old['motion']['overlap'] or new['motion']['ball_jumps']
            or new['motion']['player_jumps'] or observed['all_supported']!=old['complete']
            or new['complete']<old['complete']):
        raise ValueError('Motion or coverage mismatch')
    evaluation=dict(before=old,after=new,changes=stats,masked=masked(control['frames'],rows))
    print(name,evaluation,flush=True)
    folder=target/name
    folder.mkdir(parents=True,exist_ok=True)
    publish(folder,d)
    (folder/'evaluation.json').write_bytes(encode(evaluation))


if __name__=='__main__':
    import sys
    from .fixture_trials import ACTIVE
    base,target=map(Path,sys.argv[1:3])
    for key in sys.argv[3:] or ACTIVE:evaluate(base,target,key)
