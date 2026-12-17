"""Season-specific event projections for cards, comparisons and player search.

Every aggregation starts from individual opportunities. Uncertain plays remain
queryable with their reason and never become a failure or a missing-value zero.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from siege_ai_v2.scouting_observations import FOCUS, LABELS, select_clips, year
from siege_engine.store import canonical

from .events import SUCCESS, FAILURE, UNKNOWN, OBSERVED
from .value import Models


TITLES = {**LABELS, "xt":"Net xT", "xt_created":"xT created", "xt_conceded":"xT conceded",
          "shots":"Shots", "goals":"Goals", "saves":"Saves", "blocks":"Shots blocked",
          "catches":"Keeper catches",
          "receptions":"Passes received", "clearances":"Clearances", "touches":"Controls",
          "won":"Possessions won", "lost":"Possessions lost", "takeon":"Take-ons won",
          "conversion":"Shot conversion", "outlets":"Outlet completion", "save":"Save rate"}
RATES = {"duels","takeon","wide","tracked","passing","pressure","conversion","outlets","save"}
AMOUNTS = {"xg","xa","xt","xt_created","xt_conceded"}
LANGUAGE = {
    "tracked":("Follows runs in behind","Loses runners in behind"),
    "wide":("Stops wide 1v1s","Gets beaten in wide 1v1s"),
    "duels":("Wins isolated duels","Gets beaten in isolated duels"),
    "takeon":("Beats the first defender","Loses the first duel"),
    "pressure":("Keeps the ball under pressure","Misplaces passes under pressure"),
}
FALLBACK = {
    "GK": ("saves","claims","catches","sweeps","outlets","passing"),
    "CB": ("tracked","duels","blocks","interceptions","balance","progressive"),
    "FB": ("wide","tracked","interceptions","balance","progressive"),
    "WB": ("runs","tracked","progressive","balance","key"),
    "ST": ("shots","runs","key","receptions"), "FW": ("shots","key","runs","receptions"),
    "CAM": ("key","shots","passing","progressive","balance"),
    "CM": ("passing","balance","progressive","key","pressure"),
    "CDM": ("balance","interceptions","pressure","progressive","passing"),
    "WM": ("runs","key","balance","progressive","passing"),
    "W": ("runs","shots","key","takeon","receptions"),
}


@dataclass(slots=True)
class Contribution:
    event: str
    mid: int
    uid: int
    duty: str
    tier: int
    kind: str
    outcome: str
    data: dict
    info: dict
    clip: dict | None = None


@dataclass
class Sample:
    yes: int = 0
    no: int = 0
    unclear: int = 0
    amount: float = 0.
    fixtures: set = field(default_factory=set)
    resolved: set = field(default_factory=set)

    def add(self, mid, outcome, value=None):
        self.fixtures.add(mid)
        if outcome==UNKNOWN:
            self.unclear += 1
            return
        self.resolved.add(mid)
        if outcome==FAILURE:
            self.no += 1
        else:
            self.yes += 1
        if value is not None:
            self.amount += value

    @property
    def n(self):
        return self.yes+self.no+self.unclear

    def bounds(self):
        return (self.yes/self.n,(self.yes+self.unclear)/self.n)

    def ok(self):
        return self.yes+self.no>=5 and len(self.resolved)>=2 and self.unclear<=.35*self.n


def evidence(c, amounts):
    """Emit one opportunity per metric, using the viewpoint of its named actor."""
    kind,out,d = c.kind,c.outcome,c.data
    item = lambda name, result=OBSERVED: (name,result,None)
    if c.duty=="keeper" and kind=="shot" and c.info["role"]=="GK":
        result=d.get("keeper_result")
        if result in (SUCCESS,FAILURE):
            yield item("save",result)
            if result==SUCCESS and d.get("isolated"):
                yield item("stops")
    elif c.duty=="provider" and kind=="shot":
        # A shot creator gets xA even when the shooter misses. Unconfirmed
        # attempts do not count as a key pass.
        yield item("key",UNKNOWN if out==UNKNOWN else OBSERVED)
        yield "xa",OBSERVED if "xg" in amounts else UNKNOWN,amounts.get("xg")
    elif c.duty=="runner" and kind=="tracked" and d.get("completed_run",out!=UNKNOWN):
        yield item("runs")
    elif c.duty=="attacker" and kind=="duel":
        yield item("takeon",{FAILURE:SUCCESS,SUCCESS:FAILURE}.get(out,UNKNOWN))
    elif c.duty=="receiver" and kind=="pass" and out==SUCCESS:
        yield item("receptions")
    elif c.duty=="actor":
        if kind=="pass":
            yield item("passing",out)
            if c.info["role"]=="GK":
                yield item("outlets",out)
            if d.get("pressure"):
                yield item("pressure",out)
            start,end=d.get("origin"),d.get("destination")
            if start and end and out==SUCCESS:
                if end[0]-start[0]>=10 and end[0]>=52.5:
                    yield item("progressive")
                if d.get("line_break"):
                    yield item("lines")
                if d.get("cutback"):
                    yield item("cutbacks")
                if d.get("layoff"):
                    yield item("layoff")
            for key in ("xt","xt_created","xt_conceded"):
                yield key,OBSERVED if key in amounts else UNKNOWN,amounts.get(key)
        elif kind=="shot":
            yield item("shots",UNKNOWN if out==UNKNOWN else OBSERVED)
            yield item("conversion",out)
            if out==SUCCESS:
                yield item("goals")
            yield "xg",OBSERVED if "xg" in amounts else UNKNOWN,amounts.get("xg")
        elif kind=="duel":
            yield item("duels",out)
            if d.get("wide"):
                yield item("wide",out)
        elif kind=="run":
            yield item("runs")
        elif kind=="tracked":
            yield item("tracked",out)
        elif kind=="won":
            yield item("won")
            if d.get("interception","loss_tick" in d):
                yield item("interceptions")
            for flag,metric in (("counter_stopped","counters"),("cutback_stopped","cutstop"),
                                ("cover_stop","cover")):
                if d.get(flag):
                    yield item(metric)
        elif kind=="aerial":
            # Keep the numerator as observed wins. Losses must survive
            # aggregation without incrementing that count.
            yield item("aerial",out)
        elif kind in ("lost","clearance","claim","catch","save","sweep","block","control"):
            yield item(dict(lost="lost",clearance="clearances",claim="claims",catch="catches",save="saves",
                            sweep="sweeps",block="blocks",control="touches")[kind])
            if kind=="control" and d.get("box"):
                yield item("box")
            if kind=="control" and d.get("progressive"):
                yield item("carry")


class Profile:
    def __init__(self):
        self.samples=defaultdict(Sample)
        self.sources=set()
        self.tiers=Counter()
        self.jobs={}
        self.roles={}

    def add(self,c,items):
        if not items:
            return
        if c.kind!="control":
            self.tiers[c.tier]+=1
            self.sources.add(c.mid)
            self.roles[c.mid]=c.info["role"]
            self.jobs[c.mid]=c.info["job"]
        for key,outcome,value in items:
            self.samples[key].add(c.mid,outcome,value)

    def render(self,scope):
        uid,season,league,role=scope
        common=Counter(self.roles.values()).most_common(1)[0][0]
        jobs=set(self.jobs.values())
        job=next(iter(jobs)) if len(jobs)==1 and next(iter(jobs)) in FOCUS else common
        stats,values,rows,pros,cons={},{},[],[],[]
        for key,s in sorted(self.samples.items()):
            def row(name,value):
                rows.append((*scope,name,value,s.yes,s.no,s.unclear,len(s.fixtures)))
                if value is not None:
                    values[name]=value
            label=TITLES[key]
            if key=="passing" and common=="GK":
                label="Outlet completion"
            note=""
            if key in AMOUNTS:
                value=round(s.amount,4) if not s.unclear and s.yes else None
                row(key,value)
                if value is None:
                    continue
                text=f"{value:.2f}"
                note=f"{s.n} actions"
            elif key in RATES:
                # A known success count and a completion rate are different
                # search fields. Neither is populated from unresolved evidence.
                resolved=s.yes+s.no
                row(key,s.yes if resolved else None)
                pct=round(100*s.yes/resolved,2) if s.ok() else None
                row(key+"_pct",pct)
                if pct is None:
                    continue
                lo,hi=s.bounds()
                text=f"{pct:.0f}%"
                note=f"{s.yes} / {resolved}"
                if s.unclear:
                    note+=f"   {s.unclear} unclear   {100*lo:.0f}–{100*hi:.0f}%"
                if key in LANGUAGE and resolved>=6 and len(s.resolved)>=3:
                    if lo>=.8:
                        pros.append(LANGUAGE[key][0])
                    elif hi<=.2:
                        cons.append(LANGUAGE[key][1])
            else:
                row(key,s.yes if s.yes else None)
                if not s.yes:
                    continue
                text=str(s.yes)
            stats[key]=dict(label=label,value=text,n=s.n,note=note)
        if "won" in values and "lost" in values:
            won,lost=values["won"],values["lost"]
            stats["balance"]=dict(label=TITLES["balance"],value=f"{won} / {lost}",
                                  n=won+lost,note="Observed changes of possession")
        focus=FOCUS.get(job,())
        if common=="GK":
            focus=("save","stops","claims","catches","sweeps","outlets")
        priority=focus+FALLBACK.get(common,())+("passing","balance","receptions","won","lost")
        order=[key for key in dict.fromkeys(priority) if key in stats and not (
            (key=="passing" and "outlets" in stats and common=="GK") or
            (key in ("won","lost") and "balance" in stats))][:5]
        obj=dict(league=league,role=role,job=job,source=sorted(self.sources),values=values,
                 stats=stats,order=order,pros=pros[:2],cons=cons[:2])
        return (*scope,len(self.sources),self.tiers[1],self.tiers[2],canonical(obj)),rows


def project(blocks,credits,current=None,*,models=None):
    """Fit once per season. Return projections without holding a SQLite writer."""
    ledger=defaultdict(Profile)
    clips=defaultdict(list)
    if models is None:
        models={k:Models(v) for k,v in blocks.items()}
    # A control on its own does not qualify as a scouting appearance.
    # Do not let an otherwise absent game inflate the touches on a card
    # whose provenance and roster checks list only other fixtures.
    credits=list(credits)
    included={(c.uid,c.mid) for c in credits if c.kind!="control" and any(evidence(c,{}))}
    for c in credits:
        if c.kind=="control" and (c.uid,c.mid) not in included:
            continue
        season,league,role=(c.info[k] for k in ("season","league","role"))
        if c.clip:
            clips[c.uid].append(c.clip)
        amounts=models[season].amounts(c.mid,c.kind,c.outcome,c.data)
        items=list(evidence(c,amounts))
        for lg in dict.fromkeys(("",league)):
            for position in ("ALL",role):
                ledger[c.uid,season,lg,position].add(c,items)
    profiles,metrics,highlights=[],[],[]
    for key,aggregate in sorted(ledger.items()):
        if not aggregate.sources:
            continue
        row,numbers=aggregate.render(key)
        profiles.append(row)
        metrics.extend(numbers)
    if current is None:
        current=max((year(s) or 0 for s in blocks),default=0)
    for uid,items in sorted(clips.items()):
        for i,item in enumerate(select_clips(items,current),1):
            highlights.append((uid,i,item["event"],item["mid"],item["kind"],canonical(item)))
    return profiles,metrics,highlights,{k:m.summary for k,m in models.items()}
