"""One compact, rebuildable projection of the validated 11v11 observations.

The raw events stay in their match receipts. A role is filtered before any
ratio is formed. A second angle can substantiate a play, never add a second
appearance or create a fourth highlight for the same player.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from .scouting_focus import TITLES, VERSION
from .scouting_form import GROUP, ROLES
from .scouting_value import models

FOCUS={
    "GK": ("save_pct","stops","claims","sweeps","passing"),
    "WCB": ("wide","tracked","cutstop","balance","progressive"),
    "CCB": ("cover","tracked","aerial","balance","interceptions"),
    "CB4": ("duels","tracked","aerial","balance","progressive"),
    "CB": ("duels","tracked","aerial","balance","progressive"),
    "FB": ("wide","tracked","balance","carry","xa"),
    "WB": ("tracked","balance","runs","cutbacks","xa"),
    "CDM": ("balance","interceptions","counters","pressure","lines"),
    "CM": ("balance","passing","progressive","xt","xa"),
    "CAM": ("xg","xa","xt","key","passing"),
    "WM": ("runs","tracked","balance","cutbacks","xa"),
    "W": ("takeon","runs","key","xg","xa"),
    "FW": ("xg","xa","key","layoff","box"),
    "ST": ("xg","xa","conversion","runs","box"),
}
LABELS={
    "stops":"1v1 stops", "claims":"Crosses claimed", "sweeps":"Sweeps won",
    "passing":"Pass completion", "balance":"Possessions won / lost",
    "wide":"Wide 1v1s won","duels":"1v1s won","tracked":"Runs tracked in behind",
    "cutstop":"Cutbacks stopped","progressive":"Progressive passes",
    "cover":"Cover stops","aerial":"Aerial wins","interceptions":"Interceptions",
    "carry":"Progressive carries","runs":"Runs in behind","cutbacks":"Cutbacks completed",
    "counters":"Counters stopped","pressure":"Passes under pressure",
    "lines":"Line-breaking passes","key":"Key passes","takeon":"Take-ons won",
    "layoff":"Layoffs retained","box":"Box touches","xa":"xA","xg":"xG","xt":"xT gained",
}
PAIRED={"passing","pressure","wide","duels","takeon","stops"}
IMPORTANCE={"last":1.0,"outside":1.0,"low_xg":.98,"save":.96,"angle":.94,"assist":.92,
            "goal":.89,"killer_pass":.87,"dribble":.84,"line_break":.82,"long_shot":.80,
            "counter_stop":.79,"pressure_pass":.77,"duel_win":.75,"claim":.74}


def year(raw):
    m=re.fullmatch(r"[sS]?(\d{1,4})",str(raw or "").strip())
    return int(m[1]) if m else None


def select_clips(candidates,current):
    def priority(item):
        season=year(item.get("season"))
        age=max(0,current-season) if current and season else 0
        return (season is not None,IMPORTANCE[item["kind"]]*(.5**age),item["date"],item["mid"],-item["at"])
    chosen=[]
    for row in sorted(candidates,key=priority,reverse=True):
        if any((row["mid"]==old["mid"] and abs(row["at"]-old["at"])<60)
                or (row["vod"]==old["vod"] and abs(row["time"]-old["time"])<10)
                for old in chosen):
            continue
        chosen.append(row)
        if len(chosen)==3:
            break
    return chosen


def major(mid,fixture,report,item,player):
    if (item.get("kind") not in TITLES or item.get("title")!=TITLES[item["kind"]]
            or item["slot"]//11^report["orientation"]!=player["side"]
            or not 0<=item["start"]<=item["at"]<item["end"]
            or not re.fullmatch(r"[0-9]{5,15}",str(report["vod"])) or report["fps"]!=6
            or not any(e[3]==item["slot"] and e[4]==item["at"] and e[7]==item["cue"] and e[8]==0
                       for e in player["focus"]["events"])):
        return
    return dict(mid=mid,date=report["date"],season=fixture.get("season",""),key=fixture["report"],
                league=fixture["league"],role=player["focus"]["role"],title=item["title"],
                kind=item["kind"],at=item["at"],clock=item.get("clock"),vod=str(report["vod"]),
                time=round(report["start"]+item["at"]/6,3),versus=report["clubs"][1-player["side"]]["name"])


def observed(items,fits,role):
    totals=Counter()
    wins=Counter()
    jobs=Counter()
    points=defaultdict(list)
    linked=defaultdict(set)
    sources=set()
    for mid,obs in items:
        sources.add(mid)
        jobs[obs["job"]]+=1
        for row in obs["events"]:
            name,ok,tick=row[:3]
            totals[name]+=1
            wins[name]+=ok
            linked[name].add(mid)
            if name in ("shot","key","move") and len(row)>9:
                points[name].append((mid,row[9]))
    job=role
    if role=="CB" and len(jobs)==1 and next(iter(jobs)) in FOCUS:
        job=next(iter(jobs))
    stats={}
    def stat(key,text,value,number,note=""):
        stats[key]=dict(label=text,value=value,n=number,note=note)
    for key,n in totals.items():
        if key in LABELS:
            title="Outlet completion" if key=="passing" and role=="GK" else LABELS[key]
            if key in ("passing","pressure"):
                if n>=5:
                    stat(key,title,f"{100*wins[key]/n:.0f}%",n,f"{wins[key]} / {n}")
                else:
                    stat(key,title,f"{wins[key]} / {n}",n)
            elif key in PAIRED:
                stat(key,title,f"{wins[key]} / {n}",n)
            elif wins[key] or key in ("lines","progressive","carry","tracked"):
                stat(key,title,str(wins[key]),n)
    changes=totals["won"]+totals["lost"]
    if changes:
        stat("balance",LABELS["balance"],f'{wins["won"]} / {wins["lost"]}',changes)
    for source,key in (("shot","xg"),("key","xa"),("move","xt")):
        values=[]
        for mid,coordinates in points[source]:
            if source=="move":
                a=fits["controls"].predict(mid,coordinates[:2])
                b=fits["controls"].predict(mid,coordinates[2:])
                if a is not None and b is not None:
                    values.append(max(0.,b-a))
            else:
                value=fits["chances"].predict(mid,coordinates)
                if value is not None:
                    values.append(value)
        # Do not silently drop unsupported shots or passes from the sample.
        if values and len(values)==totals[source]:
            n=len(values)
            unit={"shot":"shot","key":"chance","move":"pass"}[source]
            suffix=("es" if unit=="pass" else "s") if n!=1 else ""
            stat(key,LABELS[key],f"{sum(values):.2f}",n,f"{n} {unit}{suffix}")
    # Narrow conclusions to repeated, directional evidence. Single recoveries
    # or unobserved opportunities cannot establish an ability or a weakness.
    pros=[]
    cons=[]
    for key,yes,no in (
        ("tracked","Follows runs in behind","Loses runs in behind"),
        ("wide","Stops wide 1v1s","Gets beaten in wide 1v1s"),
        ("duels","Wins isolated duels","Gets beaten in isolated duels"),
        ("takeon","Beats the first defender","Loses the first duel"),
        ("stops","Stops one-on-ones","Concedes in one-on-ones")):
        n=totals[key]
        if n<6 or len(linked[key])<3:
            continue
        if wins[key]/n>=.8:
            pros.append(yes)
        elif wins[key]/n<=.2:
            cons.append(no)
    ordered=[key for key in FOCUS.get(job,()) if key in stats]
    # Store every observed count for search, comparisons and later analyses.
    # No value is generated for an unobserved field.
    numbers={k:wins[k] for k in totals if k not in ("moving","move")}
    if changes:
        numbers.update(won=wins["won"],lost=wins["lost"])
    for key in ("passing","pressure"):
        if totals[key]>=5:
            numbers[key+"_pct"]=round(100*wins[key]/totals[key],2)
    for key in ("xg","xa","xt"):
        if key in stats:
            numbers[key]=float(stats[key]["value"])
    return dict(job=job,source=sorted(sources),stats=stats,order=ordered,values=numbers,
                pros=pros[:2],cons=cons[:2],opportunities=dict(totals))

def build(fixtures,reports,current=None):
    """Compile role and league intersections without changing the report."""
    matches={m:s for m,s in reports.items() if m in fixtures and s.get("publication") is False
             and (s.get("focus") or {}).get("version")==VERSION and fixtures[m].get("report")
             and s.get("orientation") in (0,1)}
    season=current or max((year(fixtures[m].get("season")) or 0 for m in matches),default=0)
    active={m:s for m,s in matches.items() if not season or year(fixtures[m].get("season"))==season}
    fits=models(active)
    ledger=defaultdict(list)
    major_events=defaultdict(list)
    for mid,summary in sorted(matches.items()):
        f=fixtures[mid]
        for user,p in summary["players"].items():
            obs=p.get("focus")
            if not obs or p.get("withdrawn"):
                continue
            uid=int(user)
            role=obs["role"]
            if (uid<=0 or role not in ROLES or GROUP.get(p["role"],p["role"])!=role
                    or any(e[3]//11^summary["orientation"]!=p["side"] for e in obs["events"])):
                raise ValueError(f"{mid} invalid observation scope")
            if mid in active and obs["events"]:
                for league in dict.fromkeys(("",f["league"])):
                    for selected in ("ALL",role):
                        ledger[uid,league,selected].append((mid,obs))
            for item in obs.get("major",()):
                clip=major(mid,f,summary,item,p)
                if clip:
                    major_events[uid].append(clip)
    players=defaultdict(lambda:dict(clips=[],profiles=[]))
    for (uid,league,role),items in sorted(ledger.items()):
        players[str(uid)]["profiles"].append(dict(league=league,role=role,**observed(items,fits,role)))
    for uid,clips in sorted(major_events.items()):
        players[str(uid)]["clips"]=select_clips(clips,season)
    return dict(schema=1,season=season,players=dict(players),
                models={k:model.model()[0] for k,model in fits.items()},
                sources={str(mid):dict(key=fixtures[mid]["report"],league=fixtures[mid]["league"],
                                       season=fixtures[mid].get("season","")) for mid in sorted(matches)})


def save(destination,data):
    # Publish a small independent file for desktop search. A reader must
    # additionally verify the pinned fixture keys against its current catalog.
    raw=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    file=Path(destination)/"observations.json"
    tmp=file.with_suffix(".partial")
    tmp.write_bytes(sha256(raw).hexdigest().encode()+b"\n"+raw)
    tmp.replace(file)
