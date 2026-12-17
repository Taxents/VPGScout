"""Game phases inferred independently of tracking completeness.

The capture mask is immutable. A score change only proposes a search window.
A goal needs a corresponding approach to the goalmouth or a measured crossing.
A camera with no detections is never by itself evidence that play stopped.
"""
from collections import Counter
from itertools import groupby
import math
import numpy as np
from .scouting_actions import DIRECT,SIDES,xy
from .replay_motion import distance
from .continuous_replay import shots


def clusters(points,limit):
    run=[]
    for t in sorted(points):
        if run and run[-1]+limit<t:
            yield run
            run=[]
        run.append(t)
    if run:yield run


def corners(radar,live,cues,prior=None,cuts=()):
    """Match the flag side *and* the occupied penalty area, preserving radar players.

    A right-hand flag can be at the near right corner or the far left one.
    A repeated aiming ray in a close shot also fools the mini-map ball model.
    The input is the pre-camera set of observations in radar coordinates.
    """
    votes={t:r[1] for t,items in cues.items() if 0<=t<len(live) and live[t]
           for r in items if r[0]=="corner" and r[1] in (-1,1)}
    out={}
    for run in clusters(votes,6):
        a,b=run[0],run[-1]
        if (len(run)<8 or b-a>100 or len(run)<.68*(b-a+1)
                or len({votes[t] for t in run})!=1 or not all(live[a:b+1])):continue
        support=Counter()
        for t in range(max(a-9,0),min(b+10,len(live))):
            if not live[t]:continue
            for side in (-1,1):
                counts=[sum(side*(p[0]-111)>38 for p in team) for team in radar[t]]
                valid=sum(counts)>=10 and min(counts)>=3
                if prior is not None and prior[t]["live"] and (t<a or t>b):
                    view=prior[t].get("camera_pose")
                    valid|=bool(view and side*(view[0]-52.5)>31 and view[3]<2.1)
                if valid:support[side]+=1
        if not support:continue
        side,n=support.most_common(1)[0]
        if n<5 or support[-side]>1:continue
        target=[207 if side==1 else 15,116 if side==votes[a] else 12,"corner",len(run)]
        # A fade at either seam can obscure the flag for two source ticks.
        # Keep the transition on the same side of each detected camera cut.
        for _ in range(2):
            if a>0 and live[a-1] and a not in cuts:a-=1
            if b+1<len(live) and live[b+1] and b+1 not in cuts:b+=1
        for t in range(a,b+1):out[t]=target
    return out


def prompt_corners(instruments,flags,cues,primary,live):
    """Resolve the 11v11 set-piece reticle from the HUD and two touchlines."""
    if not instruments or not flags:return {}
    rows=instruments["rows"]
    calls=[r["t"] for r in rows if any(s in ("CHANGEKICKTAKER","USESETPIECE")
            and q>=.56 for s,q in r.get("prompts",()))]
    votes={t:r[1] for t,v in cues.items() for r in v if r[0]=="corner" and r[1] in (-1,1)}
    out={}
    for group in clusters(calls,18):
        if len(group)<2:continue
        a,b=max(0,group[0]-10),min(len(rows),group[-1]+10)
        detected={t:s for t,s in flags.items() if a<=t<b}
        if len(detected)<8:continue
        strong=Counter(s for t,s in votes.items() if a<=t<b)
        edges=strong if strong and max(strong.values())>=8 else Counter(detected.values())
        sign,count=edges.most_common(1)[0]
        if count<8 or count<6*edges[-sign]:continue
        start=max(0,min(detected)-1)
        end=min(len(rows),max(detected)+2)
        # A view of the pitch before or after a close-up determines the end.
        # Neither the reticle nor the camera alone can determine a quadrant.
        support=Counter()
        for i in range(max(0,start-24),min(len(rows),end+24)):
            pose=primary[i].get("camera_pose")
            if not (live[i] and pose and pose[3]<2.35 and abs(pose[0]-52.5)>27):continue
            side=1 if pose[0]>52.5 else -1
            support[side]+=1
        if not support:continue
        side,n=support.most_common(1)[0]
        if n<4 or support[-side]>1:continue
        for t in range(start,end):
            if live[t]:
                out[t]=[207 if side==1 else 15,116 if side==sign else 12,"corner",count]
    return out


def wall_setup(frames,instruments):
    if not instruments:return
    controls=instruments["rows"]
    calls=[r["t"] for r in controls if any(s in ("MOVEWALLLEFT","MOVEWALLRIGHT","JUMPWALL","WALLCHARGE")
                                         and q>=.59 for s,q in r.get("prompts",()))]
    for group in clusters(calls,18):
        obs=[t for t in group if frames[t]["live"] and frames[t]["ball"][2] in DIRECT]
        if len(obs)<2:continue
        spot=np.median([xy(frames[t]["ball"]) for t in obs],axis=0)
        if any(math.dist(spot,xy(frames[t]["ball"]))>1.8 for t in obs):continue
        left=right=obs[0]
        # Short missing slices can be caused by a scoreboard notification.
        # Only mark actual samples at the stationary location.
        fixed=set()
        for side in (-1,1):
            for step in range(0,135 if side==1 else 24):
                t=obs[0]+step*side
                if not 0<=t<len(frames):break
                v=frames[t]
                if not v["live"]:
                    if min(abs(t-k) for k in fixed)>4:break
                    continue
                if not v.get("camera_pose") or math.dist(xy(v["ball"]),spot)>1.95:break
                fixed.add(t)
        if len(fixed)<12:continue
        yield dict(start=min(fixed),end=max(fixed)+1,held=sorted(fixed),prompts=group,
                   spot=spot.round(2).tolist())


def breaks(frames,instruments):
    """Identify a close-up by both its screen layout and a verified restart."""
    if not instruments:return {}
    controls=instruments["rows"]
    out={}
    for r in wall_setup(frames,instruments):
        for t in r["held"]:out[t]="free_kick"
        a=r["start"]
        end=next((k for k in range(a-1,max(-1,a-15),-1) if frames[k]["live"]),None)
        if end is None or end==a-1:continue
        t=end
        while t>0 and frames[t-1]["live"] and not frames[t]["cut"] and end-t<60:t-=1
        if (end-t>=5 and not any(f.get("camera_pose") or f.get("transform") for f in frames[t:end+1])
            and np.median([r["turf"] for r in controls[t:end+1]])<65
            and np.median([r["turf"] for r in controls[a:a+6]])>77):
            for k in range(t,end+1):out[k]="foul_closeup"
    return out


def kickoff(f):
    if not f["live"]:return False
    if f.get("camera_mode")=="kickoff" or (f.get("restart") or [None])[0]=="kickoff":
        return distance(f["ball"],[111,64])<2.8
    pose=f.get("camera_pose")
    if not pose or abs(pose[0]-52.5)>1.1 or abs(pose[1]-38)>4:return False
    bands=[[p[1:3] for p in f[k] if p[3] in DIRECT] for k in SIDES]
    if min(map(len,bands))<3 or sum(map(len,bands))<9:return False
    halves=sorted((sum(p[0]<110 for p in v)/len(v) for v in bands))
    return (halves[0]<=.18 and halves[1]>=.82 and
            any(distance(p,[111,64])<2 for team in bands for p in team))


def setup_positions(frames,prior,corner):
    out=dict(corner)
    near={t for t,f in enumerate(frames) if kickoff(f) or kickoff(prior[t])}
    for run in clusters(near,3):
        if len(run)<5:continue
        for t in range(run[0],run[-1]+1):
            f=frames[t]
            if not f["live"] or t in out:continue
            if f["ball"][2] in DIRECT and distance(f["ball"],[111,64])>2.7:continue
            out[t]=[111,64,"kickoff",len(run)]
    return out


def goal_crossing(frames,tick):
    """Look backwards from OCR for a directed entry. Do not mask ongoing play."""
    candidates=[]
    for t in range(max(2,tick-42),min(len(frames),tick+1)):
        f=frames[t]
        if not f["live"] or f.get("cut") or f["ball"][2]==7:continue
        if f.get("goal_context") and abs(f["goal_context"][0]-tick)<=3:
            return f["goal_context"][2]
        x,y=xy(f["ball"])
        side=1 if x>52.5 else -1
        dx=x-105 if side>0 else -x
        if abs(y-34)>5.2 or not -1.7<=dx<=3:continue
        history=[]
        for u in range(t-1,max(-1,t-7),-1):
            if not frames[u]["live"] or frames[u+1].get("cut"):break
            ball=frames[u]["ball"]
            if ball[2] in DIRECT:history.append(xy(ball))
        if not history or max(side*(x-p[0]) for p in history)<2.5:continue
        if min(abs(y-p[1]) for p in history)>7:continue
        candidates.append((dx>=-.4,f["ball"][2] in DIRECT,t))
    if candidates:
        # Keep the shot, deflection and the line crossing. The aftermath starts
        # on the following ticks, never at the start of the search window.
        return max(candidates)[2]


def goal_intervals(frames,changes,setups):
    for change in changes:
        event=round(float(change["timestamp_s"])*6)
        if not (0<=event<len(frames) and change.get("score")):continue
        t=goal_crossing(frames,event)
        if t is None:continue
        a=t+2
        if frames[t].get("net_fit"):
            a=t+max(1,math.ceil(frames[t]["net_fit"]["hit"]/5))
        b=a
        for i in range(a,min(len(frames),t+64)):
            f=frames[i]
            if not f["live"] or i in setups or f.get("restart"):break
            # A hard switch back to midfield often precedes the score reader.
            pose=f.get("camera_pose")
            if pose and abs(pose[0]-52.5)<9:break
            if (f["ball"][2] in DIRECT and 26<xy(f["ball"])[0]<79):break
            if i>=event+8 and f.get("cut"):break
            b=i+1
        if b-a>=3:yield a,b,t,event,change["score"]

def annotate(data,changes,setups,instruments=None):
    """Describe exclusions explicitly. Never remove a sampled frame from the replay."""
    frames=data["frames"]
    phases={}
    for t,f in enumerate(frames):
        if not f["live"]:continue
        if t in setups:phases[t]=setups[t][2]
        elif f.get("kick_view") or f.get("flag_setup"):phases[t]="corner"
        elif f.get("throw_fit"):phases[t]="throw_in"
        elif f.get("restart"):phases[t]="restart"
        elif f.get("stop"):phases[t]="stoppage"
    goals=[]
    for a,b,t,u,score in goal_intervals(frames,changes,setups):
        goals.append(dict(start=a,end=b,crossing=t,read=u,display=score))
        for i in range(a,b):phases[i]="post_goal"
    for i,phase in breaks(frames,instruments).items():phases.setdefault(i,phase)
    for t,f in enumerate(frames):
        f.pop("review_phase",None)
        if t in phases:f["review_phase"]=phases[t]
    counts=Counter(phases.values())
    counts["open"]=sum(f["live"] for f in frames)-len(phases)
    values=dict(counts=dict(counts),goals=goals)
    data["phases"]=values
    return values


def breakdown(frames):
    profile={}
    for f in frames:
        if not f["live"]:continue
        row=profile.setdefault(f.get("review_phase","open"),Counter())
        players=[p[3] for k in SIDES for p in f[k]]
        ball=f["ball"][2]
        row.update(samples=1,complete=int(ball!=7 and 7 not in players),
                   player_supported=int(7 not in players),ball_supported=int(ball!=7),
                   direct=int(ball in DIRECT and all(v in DIRECT for v in players)))
    return {k:dict(v) for k,v in profile.items()}
