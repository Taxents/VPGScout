"""Fixture-scoped evidence for looking up a sequence by participant or time."""
from bisect import bisect_left
from collections import Counter,defaultdict
from math import isfinite
import json

from .scouting_actions import SIDES,DIRECT,boundary


def clock_chain(records):
    """Keep the longest plausible run in each separately filmed period."""
    if len(records)<2:return []
    start=0
    clean=[]
    for stop in range(1,len(records)+1):
        if stop<len(records) and records[stop][0]-records[stop-1][0]<=108:continue
        seq=records[start:stop]
        start=stop
        scores=[]
        links=[]
        for i,(t,v) in enumerate(seq):
            best,link=1.,None
            for j in range(i-1,-1,-1):
                u,w=seq[j]
                if t-u>145:break
                if not 0<=v-w<=1.55*(t-u)+1:continue
                # The game runs faster during play, then switches to a
                # slower or stopped clock. Prefer readings consistent with
                # these slopes only to resolve ties between valid runs.
                speed=(v-w)/(t-u)
                adjustment=.08*min(abs(speed-1.25),abs(speed-1/6),speed)
                score=scores[j]+1-adjustment
                if score>best:best,link=score,j
            scores.append(best)
            links.append(link)
        i=max(range(len(seq)),key=scores.__getitem__)
        chosen=[]
        while i is not None:
            chosen.append(seq[i])
            i=links[i]
        if len(chosen)>=2:clean.extend(reversed(chosen))
    return clean


class MatchClock:
    """Map replay ticks to the visible FC clock only between compatible reads."""

    def __init__(self,records,count):
        times=defaultdict(set)
        for t,clock in records:
            if (not all(type(v) in (float,int) and isfinite(v) for v in (t,clock))
                  or t<0 or t*6>=count or not 0<=clock<4*3600):continue
            if round(t*6)<count:times[round(t*6)].add(round(clock))
        raw=sorted([t,next(iter(v))] for t,v in times.items() if len(v)==1)
        self.anchors=clock_chain(raw)
        self.rejected=len(times)-len(self.anchors)
        self.ticks=[t for t,_ in self.anchors]

    def rate(self,i):
        if not 0<i<len(self.anchors):return
        a,x=self.anchors[i-1]
        b,y=self.anchors[i]
        if b-a>36:return
        speed=(y-x)/(b-a)
        if 1.1<=speed<=1.45:return 1.25
        if .09<=speed<=.29:return 1/6
        if speed==0:return 0.

    def at(self,t):
        i=bisect_left(self.ticks,t)
        if i<len(self.ticks) and self.ticks[i]==t:return self.anchors[i][1]
        if i==0 or i==len(self.ticks):return None
        a,ca=self.anchors[i-1]
        b,cb=self.anchors[i]
        if b-a>36 or not 0<=(cb-ca)/(b-a)<=1.55:return None
        # A single change of pace can be located when there are consistent
        # neighbouring rates on both sides. Do not extrapolate into a pause.
        l,r=self.rate(i-1),self.rate(i+1)
        if l is not None and r is not None and abs(l-r)>.85:
            u=(cb-ca-r*(b-a))/(l-r)
            if 0<u<b-a:
                dt=t-a
                return round(ca+min(u,dt)*l+max(0.,dt-u)*r)
        return round(ca+(cb-ca)*(t-a)/(b-a))


def clock_for(source,data):
    if data.get("source_screen"):
        raw=data["source_screen"]
    elif source.parent.parent.name=="scouting-reconstructions":
        raw=json.loads((source.parent/"scoreboard.json").read_bytes())
    else:raw={}
    return MatchClock(raw.get("coverage",{}).get("clock_timeline",[]),len(data["frames"]))


def actor_sources(identity):
    for source,rows in (
        ("handle",identity.get("intervals",[])),("text",identity.get("text_windows",[])),
        ("controller",identity.get("controller_leads",[])),("joint",identity.get("joint",[])),
        ("broadcast",identity.get("broadcast",{}).get("windows",[]))):
        for row in rows:
            yield "shirt" if row.get("source")=="shirt" else source,row
    for row in identity.get("nickname_windows",()):
        yield "nickname",row
    for row in identity.get("palette",()):
        # A colour learned from a short alias is still a marker observation.
        # It is not a reading of that alias on each subsequent frame.
        yield "nickname_marker" if row["source"]=="nickname" else row["source"],row


class Evidence:
    """One observation per tick. Overlapping aliases abstain for both players.

    A controller ID, lexicon proposal and plain OCR on the same display
    are correlated. Never report them as independent votes of confidence.
    """

    def __init__(self,frames,identity,clubs):
        self.by_slot=defaultdict(dict)
        self.by_uid=defaultdict(dict)
        self.disputes={(t,k) for k,ticks in identity.get("blocked_ticks",()) for t in ticks}
        self.orientation=identity.get("orientation")
        if self.orientation not in (0,1):return
        sources=defaultdict(set)
        slots=defaultdict(set)
        people=defaultdict(set)
        for kind,r in actor_sources(identity):
            u,k=r["uid"],r["slot"]
            if u not in clubs or not 0<=k<22 or clubs[u]^self.orientation!=k//11:continue
            for t in set(r["ticks"]):
                if not 0<=r["start"]<=t<r["end"]<=len(frames):
                    raise ValueError("unbound person observation")
                f=frames[t]
                side=SIDES[k//11]
                if (boundary(f) or f.get("supplemental_pose") or k in f.get("track_dispute",())
                        or len(f[side])!=11 or f[side][k%11][3] not in DIRECT):continue
                sources[t,k,u].add(kind)
                slots[t,k].add(u)
                people[t,u].add(k)
        for (t,k,u),kinds in sources.items():
            if (t,k) in self.disputes or len(slots[t,k])>1 or len(people[t,u])>1:
                self.disputes.add((t,k))
                continue
            self.by_slot[k][t]=(u,kinds)
            self.by_uid[u][t]=(k,kinds)

    def within(self,k,a,b):
        seen=defaultdict(list)
        for t in range(a,b):
            if (t,k) in self.disputes:return
            if (v:=self.by_slot[k].get(t)):seen[v[0]].append((t,v[1]))
        if len(seen)!=1:return
        uid,rows=next(iter(seen.items()))
        if len(rows)<2:return
        counts=Counter(cue for t,kinds in rows for cue in kinds)
        cue=next((c for c in ("handle","shirt","text","broadcast","nickname","joint",
                              "controller","calibrated","nickname_marker") if counts[c]>=2),None)
        if not cue:return
        return dict(uid=uid,source=cue,n=len(rows),first=rows[0][0],last=rows[-1][0])

    def summary(self):
        return {uid:dict(samples=len(hits),times=sorted(hits),
                    sources=dict(Counter(k for slot,cues in hits.values() for k in cues)))
                for uid,hits in self.by_uid.items() if hits}


def describe(frames,control,clock,people):
    for s in control["spells"]:
        s["clock"]=clock.at(s["first"])
        s["person"]=people.within(s["slot"],s["first"],s["last"]+1)
        if s.get("grade")=="redirect" and s["person"] is None:
            t,k=s["first"],s["slot"]
            if (0<t<len(frames)-1 and not frames[t].get("cut") and not frames[t+1].get("cut")
                    and all(not boundary(f) for f in frames[t-1:t+2])):
                context=people.within(k,t-1,t+2)
                if context and context["n"]==3:
                    s["person"]=dict(context,around_redirect=True)
    control["identity_disputes"]=len(people.disputes)
    control["clock_anchors"]=clock.anchors
    control["clock_rejected"]=getattr(clock,"rejected",0)
    control["appearances"]=people.summary()
    return control
