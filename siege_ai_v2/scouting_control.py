"""Offline decoding of possession hypotheses from all 22 tracks and the ball.

Each step has exactly one holder, moving ball, challenge, flight or unknown.
A nameplate is a small tie breaker, never a touch. A clock break, dead ball,
or camera reset ends the sequence. Forward and backward scores compare the
chosen actor with an alternative at the same time. Scores are not probabilities.
"""
from collections import Counter,defaultdict
from itertools import groupby
from math import dist
import numpy as np
from .scouting_actions import DIRECT,SIDES,xy,boundary,position

FREE,DUEL,AIR,UNKNOWN=22,23,24,25
STATES=("moving","contested","flight","unknown")
MODEL="offline-control-3"
NEG=-1e6


def spans(frames,excluded):
    start=None
    for t,f in enumerate(frames):
        blocked=(t in excluded or boundary(f) or not f.get("ball") or
                 any(len(f.get(k,()))!=11 for k in SIDES))
        if start is not None and (blocked or f.get("cut")):
            yield start,t
            start=None
        if start is None and not blocked:start=t
    if start is not None:yield start,len(frames)


def evidence(frames,trace,focus):
    n=len(frames)
    coords=np.array([[[*xy(p[1:]),p[3]] for side in SIDES for p in f[side]] for f in frames])
    ball=np.array([[*xy(f["ball"]),f["ball"][2]] for f in frames])
    z=np.array([(f.get("flight3d") or {}).get("z",0) for f in frames])
    seen=np.isin(coords[:,:,2],DIRECT)
    direct=np.isin(ball[:,2],DIRECT)
    repaired=np.asarray([bool(f.get("challenge_pixel")) for f in frames])
    blocked=ball[:,2]==7
    missing=coords[:,:,2]==7
    contact=np.zeros((n,22),int)
    attention=np.zeros((n,22),bool)
    unstable=np.zeros((n,22),bool)
    for t,f in enumerate(frames):
        for slot in f.get("track_dispute",()):unstable[t,slot]=True
        if t in focus:attention[t,focus[t]]=True
        for slot in trace.get(t,()):contact[t,slot]+=1
    # A corrected display sample stays estimated. Only a source-centre
    # camera hit and a separate foot observation can support control here.
    direct|=repaired&(contact.sum(axis=1)>0)
    delta=ball[:,None,:2]-coords[:,:,:2]
    near=np.linalg.norm(delta,axis=2)
    if n>1:
        speed=np.linalg.norm(np.diff(ball[:,:2],axis=0),axis=1)
        relative=np.linalg.norm(np.diff(delta,axis=0),axis=2)
        slip=np.minimum(np.vstack([relative[:1],relative]),np.vstack([relative,relative[-1:]]))
        motion=np.minimum(np.r_[speed[0],speed],np.r_[speed,speed[-1]])
    else:slip=np.zeros_like(near);motion=np.zeros(1)
    ranked=np.where(missing|unstable,100.,near)
    idx=np.argsort(ranked,axis=1,kind="stable")
    rows=np.arange(n)
    first,second=ranked[rows,idx[:,0]],ranked[rows,idx[:,1]]
    both=(idx[:,0]//11!=idx[:,1]//11)&(second<2.35)&(second-first<1.1)
    margin=np.where(idx[:,:1]==np.arange(22),second[:,None]-ranked,
                    first[:,None]-ranked)
    local=2.35-1.10*near-.42*near**2+.41*np.clip(margin,-1.3,1.3)
    local+=.51*attention+1.50*np.log1p(contact)
    local-=.62*np.minimum(4,slip)+.38*np.maximum(0.,motion[:,None]-1.2)
    local-=.87*(~seen)+1.1*(~direct[:,None])
    local-=.76*both[:,None]*(contact==0)
    local-=np.clip(z[:,None]-.45,0.,1.5)*2.
    allowed=(~missing & ~unstable & ~blocked[:,None] & (z[:,None]<1.05) &
             ((near<2.45)|((contact>=1)&(near<3.25))))
    local[~allowed]=NEG
    out=np.full((n,26),NEG)
    out[:,:22]=local
    out[:,FREE]=np.clip(.95*(first-1.5)+.28*(motion-1.25),-.9,2.0)
    out[:,DUEL]=np.where(both,1.4-.45*(second-first),-.98)
    out[:,AIR]=np.where(z>=.68,np.minimum(3.2,.9+z),NEG)
    out[:,UNKNOWN]=np.where(direct,-.78,.17)
    out[blocked,:]=NEG
    out[blocked,UNKNOWN]=1.
    # A cautious default when projected camera-only evidence has failed.
    supplemental=np.array([bool(f.get("supplemental_pose")) for f in frames])
    out[supplemental,:22]=NEG
    out[supplemental,UNKNOWN]=1.25
    return dict(local=out,range=near,nearest=first,contact=contact,focus=attention,
                measured=direct[:,None]&seen&(~unstable),seen=seen,known=~blocked,air=z,
                contested=both,points=coords[:,:,:2],ball=ball[:,:2],direct=direct,repaired=repaired)


def transition():
    scores=np.full((26,26),-.32)
    scores[:22,:22]=-2.05
    scores[22:,22:]=-.12
    np.fill_diagonal(scores,.42)
    scores[FREE,FREE]=.14
    scores[AIR,AIR]=.38
    scores[DUEL,DUEL]=.22
    scores[UNKNOWN,UNKNOWN]=.09
    scores[FREE,AIR]=scores[AIR,FREE]=.12
    return scores


def viterbi(local):
    """Compute max marginals without running the solver again for each player."""
    if local.ndim!=2 or len(local)==0 or local.shape[1]!=26 or not np.isfinite(local).all():
        raise ValueError("invalid state likelihoods")
    steps=transition()
    forward=np.empty_like(local,dtype=float)
    ptr=np.zeros_like(local,dtype=np.int16)
    forward[0]=local[0]
    for i in range(1,len(local)):
        p=forward[i-1,:,None]+steps
        ptr[i]=p.argmax(0)
        forward[i]=local[i]+p.max(0)
    states=np.empty(len(local),dtype=int)
    states[-1]=forward[-1].argmax()
    back=np.zeros(26)
    totals=np.empty_like(forward)
    totals[-1]=forward[-1]
    for i in range(len(local)-2,-1,-1):
        states[i]=ptr[i+1,states[i+1]]
        back=(steps+(back+local[i+1])[None,:]).max(1)
        totals[i]=forward[i]+back
    chosen=totals[np.arange(len(local)),states].copy()
    totals[np.arange(len(local)),states]=-np.inf
    return states,chosen-totals.max(1)


def contact_runs(trace,segments=None):
    by_tick=defaultdict(list)
    for i,hit in trace.items():
        i=int(i)
        if not hit or hit[1] is None:continue
        if type(hit[1])!=int or not 0<=hit[1]<22 or i<0:raise ValueError("bad contact evidence")
        if segments is not None:
            # A 30 Hz hit can be supported by two adjacent 6 Hz frames.
            # Never borrow an excluded touch across a reset or a stoppage.
            a,sub=divmod(i-2,5)
            b=a+int(bool(sub))
            if a<0 or b>=len(segments) or segments[a]<0 or segments[a]!=segments[b]:continue
        by_tick[i//5].append(hit[1])
    return by_tick


def redirect(obs,t,k):
    """Two distinct 15 Hz feet plus a turn anchored on both sides of one tick."""
    if (t<2 or t+2>=len(obs["ball"]) or obs["contact"][t,k]<2 or obs["range"][t,k]>1.15
            or obs["repaired"][t] or obs["contested"][t] or not obs["measured"][t,k]
            or np.min(np.delete(obs["range"][t],k))<2.8):return
    ix=slice(t-2,t+3)
    if (not obs["known"][ix].all() or int(obs["direct"][ix].sum())<4
            or obs["air"][ix].max()>.42):return
    for z in range(t-1,t+2):
        if obs["contact"][z].sum()!=obs["contact"][z,k]:return
    p=obs["ball"][t]
    arrive=p-obs["ball"][t-2]
    depart=obs["ball"][t+2]-p
    first,second=np.linalg.norm(arrive),np.linalg.norm(depart)
    if min(first,second)<3.1 or max(first,second)>12.5:return
    cosine=np.clip(arrive@depart/(first*second),-1.,1.)
    if cosine>.72:return
    for mid,a,b in ((t-1,t-2,t),(t+1,t,t+2)):
        if dist(obs["ball"][mid],(obs["ball"][a]+obs["ball"][b])/2)>1.05:return
    return round(float(np.degrees(np.arccos(cosine))),1)


def collect(obs,states,margins,base,segment):
    for k,g in groupby(range(len(states)),key=lambda t:int(states[t])):
        if k>=22:continue
        ts=list(g)
        a,b=ts[0],ts[-1]+1
        length=b-a
        near=obs["range"][a:b,k]
        measured=obs["measured"][a:b,k] & (near<=1.95)
        count=obs["contact"][a:b,k]
        observed=(measured | ((count>0)&obs["seen"][a:b,k]&(near<2.2)))
        body=int(count.sum())
        support=int(observed.sum())
        direct=int(measured.sum())
        margin=float(np.median(margins[a:b]))
        clean=int((measured & ~obs["contested"][a:b] & (margins[a:b]>.5)).sum())
        if not support or margin<.3:continue
        turn=redirect(obs,a,k) if length==1 and clean==1 and margin>=1. else None
        if turn:
            grade="redirect"
        elif body>=2 and direct>=1 and (support>=2 or (clean==1 and body>=3)):
            grade="feet"
        elif length>=3 and clean>=2 and direct>=max(2,.5*length) and margin>=.85:
            grade="sustained"
        elif body or direct>=2:
            grade="possible"
        else:continue
        indices=np.flatnonzero(observed)+a
        first,last=map(int,(indices[0],indices[-1]))
        feet=[base+t for t in range(a,b) if obs["contact"][t,k]]
        yield dict(start=base+a,end=base+b,first=base+first,last=base+last,
                   segment=segment,slot=k,grade=grade,feet=feet,body_samples=body,
                   measured=direct,observations=support,margin=round(margin,2),
                   measured_first=bool(measured[first-a]),measured_last=bool(measured[last-a]),
                   attention=int(obs["focus"][a:b,k].sum()),
                   travel_m=round(dist(obs["points"][first,k],obs["points"][last,k]),1),
                   contested=int(obs["contested"][a:b].sum()),turn=turn,
                   corrected=int(obs["repaired"][a:b].sum()))


def outcome(left,right,obs,states,base):
    """An exchange describes the observed endpoints. Blame and intent stay open."""
    a,b=left["last"]-base,right["first"]-base
    k,j=left["slot"],right["slot"]
    assert a<b
    same=k//11==j//11
    distance=dist(obs["ball"][a],obs["ball"][b])
    trail=obs["ball"][a:b+1]
    speed=np.linalg.norm(np.diff(trail,axis=0),axis=1)
    states_between=states[a+1:b]
    air=float(np.max(obs["air"][a:b+1]))
    checks=np.arange(a+1,b)
    other=[q for t in checks for q in np.flatnonzero(obs["contact"][t]).tolist() if q not in (k,j)]
    observed=int(obs["direct"][a:b+1].sum())
    close=int((states_between==DUEL).sum())
    unknown=int((states_between==UNKNOWN).sum())
    third=any(p<22 and p not in (j,k) for p in states_between)
    reason=None
    if b-a>28:reason="long interval"
    elif "possible" in (left["grade"],right["grade"]):reason="uncertain endpoint"
    elif not left["measured_last"] or not right["measured_first"]:reason="estimated endpoint"
    elif np.any(~obs["known"][a:b+1]):reason="missing ball"
    elif other or third:reason="another possible contact"
    elif unknown>=3:reason="unclear control"
    elif speed.max()>7.1:reason="abrupt ball movement"
    elif k==j and distance>12 and b-a>7:reason="unresolved return"
    elif same and k!=j and distance<2.75:reason="short exchange"
    elif same and close>1:reason="intervening contest"
    elif b-a>=5 and observed<.4*(b-a+1) and air<=1.:reason="limited direct ball evidence"
    elif air>1. and b-a>=5 and observed<2:reason="flight endpoints uncertain"
    elif b-a>=5 and sum(speed)>distance*1.65+3.:reason="indirect route"
    if reason:kind="unresolved"
    elif k==j:kind="retained"
    elif same:kind="transfer"
    else:kind="change"
    return dict(start=left["start"],release=left["last"],received=right["first"],end=right["end"],
                source=k,target=j,result=kind,reason=reason,distance=round(distance,1),
                flight=round(air,1),direct=observed,contested=close,unknown=unknown,other=sorted(set(other)),
                same=same,segment=left["segment"])


def decode(frames,trace=None,focus=None,excluded=(),*,projection=None):
    from .scouting_redirects import protect
    focus=focus or {}
    blocked=set(excluded)
    segments=list(spans(frames,blocked))
    labels=np.full(len(frames),-1,dtype=int)
    for i,(a,b) in enumerate(segments):labels[a:b]=i
    contacts=contact_runs(trace or {},labels)
    raw=[]
    spells=[]
    edges=[]
    stats=Counter()
    for segment,(a,b) in enumerate(segments):
        rows=frames[a:b]
        obs=evidence(rows,{t:contacts[t+a] for t in range(b-a) if t+a in contacts},
                     {t:focus[t+a] for t in range(b-a) if t+a in focus})
        states,margins=viterbi(obs["local"])
        stats.update("near" if v<22 else STATES[v-22] for v in states)
        parts=list(collect(obs,states,margins,a,segment))
        for left,right in zip(parts,parts[1:]):
            edge=outcome(left,right,obs,states,a)
            edges.append(protect(edge,frames,projection,trace,focus))
        spells.extend(parts)
        for k,g in groupby(range(b-a),key=lambda t:int(states[t])):
            ts=list(g)
            raw.append([a+ts[0],a+ts[-1]+1,k if k<22 else STATES[k-22]])
    return dict(model=MODEL,states=raw,spells=spells,edges=edges,coverage=dict(stats),
                counts=dict(Counter(e["result"] for e in edges)),
                quality=dict(Counter(r["grade"] for r in spells)),
                withheld=dict(Counter(e["reason"] for e in edges if e["reason"])),
                publication=False)
