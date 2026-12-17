"""Reproduce the 17-report development cohort and measure opportunity yield.

The generated counts are evidence audits, not human precision or recall.
Every rating remains independent of video. Only the private lab is written.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import time

from .scouting.run import archived
from .scouting.value import Models
from .scouting.profiles import Contribution, evidence
from .scouting.possession import UNRESOLVED
from .store import connect, context


LAB = Path(__file__).resolve().parents[1] / "siege-studio/validation/engine-v3-20261214"


def audit(runs, *, expected=None):
    """Include every declared lineup, even if its camera side was unresolved."""
    seen, people, named, keepers, active_keepers = set(),set(),set(),set(),set()
    duties, events, resolved, channels, refusals, coverage = (Counter() for _ in range(6))
    kinds = defaultdict(Counter)
    ratings = defaultdict(dict)
    clips = []
    qualifying=set()
    goalkeeping=set()
    difficult=set()
    confirmed_duels=0
    measures_by_duty=defaultdict(Counter)
    keeper_resolved=set()
    clear_controls=0
    named_appearances=set()
    review_by_match={}
    motion={}
    all_controls,named_controls,departures,states=(Counter() for _ in range(4))
    for run in runs:
        if run.mid in seen:
            raise ValueError("A second perspective cannot supply a second appearance")
        seen.add(run.mid)
        roster = {r[2]:r[4] for r in run.participants}
        if expected is not None:
            declared=expected.get(run.mid,{})
            if (len(declared)!=22 or len(roster)!=len(run.participants)
                    or (roster and roster!=declared) or (not roster and run.credits)):
                raise ValueError("Measured participants differ from the declared fixture")
            roster=declared
        people.update(roster)
        keepers.update((run.mid,uid) for uid,role in roster.items() if role=="GK")
        details=json.loads(run.header[-1])
        states.update(details.get("possession",{}))
        proof=details.get("diagnostics",{}).get("motion",{})
        if proof:
            motion[run.mid]=proof
        ratings[run.header[9]][run.mid]=details["training"]
        by_id={row[0]:row for row in run.events}
        before=len(named_appearances)
        if len(by_id)!=len(run.events):
            raise ValueError("Repeated event key")
        for key,mid,rev,a,b,stamp,clock,side,kind,result,reason,data in run.events:
            events[kind] += 1
            if kind=="control":
                all_controls[json.loads(data).get("control_result","unobserved_gap")]+=1
            kinds[kind][result] += 1
            if kind in ("pass","tracked","duel","shot") and result=="unresolved":
                refusals[kind+"."+reason]+=1
            if tag:=json.loads(data).get("major"):
                clips.append(dict(mid=mid,tick=a,kind=tag))
        for key,uid,duty,slot,tier,conf,cue_tick,cue,proof in run.credits:
            event=by_id[key]
            kind,outcome=event[8:10]
            if uid not in roster or tier not in (1,2):
                raise ValueError("Unbound or anonymous credit")
            channels[cue]+=1
            duties[kind+"."+duty]+=1
            if duty=="actor":
                coverage[kind+"."+outcome]+=1
                if kind=="control":
                    clear_controls+=1
                    body=json.loads(event[-1])
                    named_controls[body.get("control_result","unobserved_gap")]+=1
                    departures[body.get("next_control","unclear")]+=1
                if outcome!="unresolved":
                    resolved[kind]+=1
            if kind!="control":
                named.add(uid)
                if roster[uid]=="GK":
                    active_keepers.add((run.mid,uid))
                contribution=Contribution(key,run.mid,uid,duty,tier,kind,outcome,
                                          json.loads(event[-1]),dict(role=roster[uid]))
                measures=list(evidence(contribution,{}))
                if measures:
                    qualifying.add(uid)
                    named_appearances.add((run.mid,uid))
                    for metric,state,_ in measures:
                        measures_by_duty[metric][state]+=1
                    if roster[uid]=="GK" and any(name in ("saves","claims","sweeps","outlets")
                                                 for name,_,_ in measures):
                        goalkeeping.add((run.mid,uid))
                        if any(name in ("saves","claims","sweeps","outlets") and state!="unresolved"
                               for name,state,_ in measures):
                            keeper_resolved.add((run.mid,uid))
                    if any(state!="unresolved" for _,state,_ in measures):
                        difficult.add(uid)
                    if kind=="duel" and duty=="actor" and outcome!="unresolved":
                        confirmed_duels+=1
        review_by_match[run.mid]=dict(appearances=len(named_appearances)-before,
                actions=len(run.events),credits=len(run.credits),
                result_conflicts=details.get("result_conflicts",0),arrivals=details.get("arrivals",{}))
    if expected is not None and seen!=set(expected):
        raise ValueError("Incomplete fixture audit")
    if sum(all_controls.values())!=events["control"] or sum(departures.values())!=clear_controls:
        raise ValueError("Unaccounted possession outcomes")
    unresolved=sum(named_controls[k] for k in UNRESOLVED)
    control_summary=dict(all=dict(all_controls),named=dict(named_controls),states=dict(states),
                named_count=clear_controls,unresolved=unresolved,
                unresolved_fraction=unresolved/clear_controls if clear_controls else None,
                following_holder=dict(departures),
                legacy_unclear_fraction=departures["unclear"]/clear_controls if clear_controls else None)
    return dict(fixtures=len(seen),accounts=len(people),qualifying_accounts=len(named),
                gk_appearances=len(keepers),gk_with_noncontrol=len(active_keepers),
                projected_accounts=len(qualifying),resolved_accounts=len(difficult),
                keeper_opportunities=len(goalkeeping),resolved_keeper_appearances=len(keeper_resolved),
                resolved_named_duels=confirmed_duels,metrics=dict(measures_by_duty),
                named_appearances=len(named_appearances),by_match=review_by_match,
                controls_without_named_actor=events["control"]-clear_controls,control=control_summary,
                opportunities=dict(kinds),total_events=sum(events.values()),
                named_duties=dict(duties),named_actor_outcomes=dict(coverage),
                resolved_actors=dict(resolved),unresolved_reasons=dict(refusals),
                cue_types=dict(channels),clips=clips,motion=motion,
                calibration={k:Models(v).summary for k,v in ratings.items()})


def run(name,folder=LAB,*,with_motion=False):
    folder=folder.resolve(strict=True)
    data=folder.parent/"attribution-20261214/design/data"
    out=folder/name
    if not name or out.resolve().parent!=folder:
        raise ValueError("Choose a new test directory")
    out.mkdir()
    started=time.monotonic()
    runs=[]
    with closing(connect(folder/"publishing/vpg_intelligence.sqlite", read_only=True)) as db:
        for path in sorted((data/"scouting-evidence").glob("*/refresh.json")):
            mid=int(path.parent.name)
            if mid==1658021:
                raise ValueError("Excluded fixture")
            extra={"sensor_root":data.parent.parent/"automatic/data"} if with_motion else {}
            r=archived(out,context(db,mid),path.parent,**extra)
            runs.append(r)
            print(mid,len(r.events),len(r.credits),flush=True)
    report=audit(runs)
    if with_motion and (len(report["motion"])!=17 or any(
            p.get("status")!="verified" for p in report["motion"].values())):
        raise ValueError("Missing or refused archive camera input")
    report.update(seconds=round(time.monotonic()-started,3))
    if (report["fixtures"],report["accounts"],report["gk_appearances"])!=(17,232,34):
        raise ValueError("The fixed evaluation set has changed")
    (out/"result.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report),flush=True)
    return report


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--name",required=True)
    cli.add_argument("--with-motion",action="store_true",help="Verify all 17 camera archives before applying measured contacts")
    options=cli.parse_args()
    run(options.name,with_motion=options.with_motion)
