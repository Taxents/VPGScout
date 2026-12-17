"""Report held-out observations and full-scene continuity. Never mutate the library."""
import json, time
from dataclasses import replace
from collections import Counter
import numpy as np
from .pitch_first import solve,distance,match,RADAR,ESTIMATE,CAMERA,PEER,resolve,ball_path
from .pitch_inputs import load,LAB


def counts(frames):
    stats=Counter()
    for f in frames:
        if not f["live"]:
            continue
        stats["live"]+=1
        team,other=f["team"],f["other"]
        for k,r in (("team",team),("other",other)):
            stats[k]+=len(r)
            stats[k+"_complete"]+=len(r)==11
            stats[k+"_empty"]+=not r
            if len(r)>11 or len(set(p[0] for p in r))!=len(r):
                raise ValueError("Duplicate or overfull side")
            for p in r:
                stats[k+"_"+str(p[3])]+=1
        stats["ball"]+=bool(f["ball"])
        if f["ball"]:
            stats["ball_"+str(f["ball"][2])]+=1
        if len(team)==len(other)==11:
            stats["all22"]+=1
            if f["ball"]:
                stats["all23"]+=1
                stats["all23_no_estimates"]+=all(p[3] in (1,3,4) for p in team+other) and f["ball"][2] in (1,3,4)
    return stats


def challenge(scene,blackout=False,secondary=None):
    # Hide 0.5 s, 1 s and 2 s from a rotating group of fragments on both
    # sides, plus the ball. No peer observations during the challenge.
    blind=[]
    hidden={}
    balls=list(scene.radar_ball)
    for t,f in enumerate(scene.radar):
        block=t//36
        n=(3,6,12)[block%3]
        if scene.live[t] and 9<=t%36<9+n:
            keep=[[],[]]
            targets=[[],[]]
            for side,g in enumerate(f):
                for j,p in enumerate(g):
                    tag=p[2] if p[2] is not None else j
                    (targets if blackout or (tag+block)%4==0 else keep)[side].append(p)
            hidden[t]=(targets,balls[t],n)
            balls[t]=None
            blind.append(keep)
        else:
            blind.append(f)
    trial=replace(scene,radar=blind,radar_ball=balls,peer={})
    if blackout:
        trial=replace(trial,lines={t:f for t,f in (scene.lines or {}).items() if t not in hidden},
                      pitch_cues={t:r for t,r in (scene.pitch_cues or {}).items() if t not in hidden},
                      turf={t:r for t,r in (scene.turf or {}).items() if t not in hidden and t-1 not in hidden},
                      ball_peaks={t:r for t,r in (scene.ball_peaks or {}).items() if t not in hidden},
                      feet=[[[],[]] if t in hidden else row for t,row in enumerate(scene.feet)],
                      camera_ball=[None if t in hidden else p for t,p in enumerate(scene.camera_ball)])
    if secondary is None:
        g,b,fits,_,_=solve(trial)
    else:
        from .dual_tracking import combine
        (g,b,fits,_,_),_=combine(trial,secondary)
    from .continuous_replay import complete,REFERENCE
    replay=[dict(live=ok,cut=t in scene.cuts,stop=t in (scene.stops or ()),
                 team=g[0][t].copy(),other=g[1][t].copy(),ball=b[t],
                 supports={"team":{},"other":{}}) for t,ok in enumerate(scene.live)]
    for t,fit in fits.items():replay[t]["transform"]=fit
    complete(replay,{key:[row[s] for row in blind] for s,key in enumerate(("team","other"))},trial)
    result={}
    for n in (3,6,12):
        out={}
        for side,key in enumerate(("team","other","ball")):
            c=Counter()
            err=[]
            for t,(targets,h,width) in hidden.items():
                if width!=n:
                    continue
                if side==2:
                    if not h:
                        continue
                    c["targets"]+=1
                    candidate=replay[t]["ball"]
                    if candidate and candidate[2]!=REFERENCE:
                        c["reconstructed"]+=1
                        c["reconstructed_within"]+=distance(h,candidate)<=1.6
                    if b[t]:
                        err.append(distance(h,b[t]))
                        c["returned"]+=1
                        c["within"]+=err[-1]<=1.6
                    continue
                truth=targets[side]
                c["targets"]+=len(truth)
                # Account for detections assigned to retained radar players first.
                pts=g[side][t]
                used={i for i,j in match([p[1:3] for p in pts],blind[t][side],2.1)}
                possible=[p for i,p in enumerate(pts) if i not in used]
                c["unassigned_output"]+=len(possible)
                pairs=match([p[1:3] for p in possible],truth,1.6)
                c["within"]+=len(pairs)
                displayed=[p[1:3] for p in replay[t][key] if p[3]!=REFERENCE]
                reserved={i for i,j in match(displayed,blind[t][side],2.1)}
                c["reconstructed_within"]+=len(match([p for i,p in enumerate(displayed)
                                                       if i not in reserved],truth,1.6))
                c["via_camera"]+=sum(possible[i][3]==CAMERA for i,j in pairs)
                c["via_estimate"]+=sum(possible[i][3]==ESTIMATE for i,j in pairs)
                if side==0 and scene.symbols:
                    c["same_symbol"]+=sum(possible[i][0]==truth[j][2] for i,j in pairs)
            if err:
                c["returned_p50_p95"]=np.percentile(err,[50,95]).round(3).tolist()
            out[key]=dict(c)
        result[n]=out
    return result


def compare(scene,groups,ball):
    stats={}
    for side,key in enumerate(("team","other","ball")):
        c=Counter()
        for t in range(9,len(ball)-9):
            if not all(scene.live[u] and u not in scene.cuts for u in range(t-9,t+10)):
                continue
            if side==2:
                p=ball[t]
                if not p or p[2]!=CAMERA or not all(scene.radar_ball[t+v] for v in (0,-9,9)):
                    continue
                c["checked"]+=1
                for flag,v in (("aligned",0),("early",-9),("late",9)):
                    c[flag]+=distance(p,scene.radar_ball[t+v])<=1.6
            else:
                pts=[p[1:3] for p in groups[side][t] if p[3]==CAMERA]
                if not pts or min(len(scene.radar[t+v][side]) for v in (0,-9,9))<5:
                    continue
                c["checked"]+=len(pts)
                for flag,v in (("aligned",0),("early",-9),("late",9)):
                    c[flag]+=len(match(pts,scene.radar[t+v][side],1.6))
                c["opposite"]+=len(match(pts,scene.radar[t][1-side],1.6))
        stats[key]=dict(c)
    return stats


if __name__=="__main__":
    for name in ("siege","noir"):
        scene,_=load(name)
        print(name,json.dumps(challenge(scene)),flush=True)
