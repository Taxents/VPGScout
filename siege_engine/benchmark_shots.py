"""Audit independent shot evidence on frozen FC 27 Clubs observations.

Compare the same possession reader with and without motion arrivals. Then remove
the evidence that justified each motion arrival in isolated counterfactuals.
These are contradiction and sensitivity tests, not labelled shot accuracy.
The output contains fixture IDs and decision ticks, never account identifiers.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from copy import copy
from dataclasses import asdict, replace
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from .benchmark_tracking import DEFAULT
from .scouting import goal_motion, optical_attempts, optical_release, shot_evidence, shots, strikes
from .scouting.attribution import Attribution
from .scouting.events import Analyse
from .scouting.recognition import bind
from .scouting.run import lineup, read_archive, reconcile_finishes
from .store import connect, context
from .tracking.timeline import CUT, ESTIMATE, Timeline
from .vision.board import finishes
from .vision.observations import Observations


def _side(event):
    return event.side if event.side is not None else event.data.get("side")


def _optical_team(analysis, event):
    """Audit the original contact and path, never a self-declared exemption."""
    data = event.data
    if data.get("release")=="measured_departure":
        return (event.slot is None and set(event.credits)<=({"keeper"} if event.reason=="keeper_parry" else set())
                and "origin" not in data and data.get("actor_withheld")=="optical_team_only"
                and _departure_bound(analysis,event))
    if (event.slot is not None or event.credits or "origin" in data
            or data.get("actor_withheld") != "optical_team_only"
            or _side(event) not in (0, 1) or "optical" not in data):
        return False
    evidence = [m for m in analysis.threats if m.boot is not None
                and m.side == _side(event) and m.first == event.start
                and abs(m.last-event.end) <= 1 and m.motion.registered
                and m.first < m.last and m.audit() == data["optical"]]
    return len(evidence) == 1


def _departure_bound(analysis,event):
    pairs=[(kick,m) for kick,m in analysis.departures if
           (m.start,m.end,m.side,m.slot,m.outcome,m.reason)==
           (event.start,event.end,_side(event),event.slot,event.outcome,event.reason)]
    if len(pairs)!=1:
        return False
    kick,m=pairs[0]
    return (event.data.get("departure")==kick.audit() and event.data.get("optical")==kick.hit.audit()
            and event.data.get("deflection")==m.data.get("deflection")
            and event.data.get("restart")==m.data.get("restart")
            and kick.hit.boot is not None and kick.hit.motion.registered and kick.hit.first==m.start
            and (m.slot is None or kick.control is not None and kick.control[1]==m.slot))


def problems(analysis, events):
    """Report concrete conflicts without treating a provider count as truth."""
    attempts = [e for e in events if e.kind == "shot"]
    saves = [e for e in events if e.kind == "save"]
    issues = []
    for i, a in enumerate(attempts):
        if a.data.get("release")=="measured_departure" and not _departure_bound(analysis,a):
            issues.append(("unbound_departure",a.start))
        if a.data.get("release")=="close_body_and_path" and not _optical_team(analysis,a):
            issues.append(("unbound_close_release",a.start))
        if any(_side(b) == _side(a) and abs(b.start-a.start) <= 1 for b in attempts[:i]):
            issues.append(("duplicate_shot", a.start))
        if any(b.kind in ("pass", "clearance") and b.slot == a.slot
               and abs(b.start-a.start) <= 1 for b in events):
            issues.append(("duplicate_release", a.start))
        if a.outcome == "unresolved":
            continue
        anonymous = (a.slot is None and set(a.credits)<= {"keeper"}
                     and a.data.get("camera_carry") == "team"
                     and a.data.get("actor_withheld") == "disputed_approach"
                     and a.data.get("side") in (0, 1)
                     and any(x.verified and x.data.get("camera_carry")=="team"
                             and x.start==a.start and x.end==a.end and x.reason==a.reason
                             and x.side==a.data["side"] and x.outcome==a.outcome
                             for x in analysis.arrivals))
        observed = analysis.direct[a.start, 22] and (
            anonymous or (a.slot is not None and analysis.direct[a.start, a.slot]))
        if not (analysis.continuous(a.start, a.end) and (observed or _optical_team(analysis, a))):
            issues.append(("unsupported_strike", a.start))
        side=a.side if a.side is not None else a.data.get("side")
        if shots.contradicts(analysis.arrivals, a.start, side, a.reason, a.end):
            issues.append(("contradictory_motion", a.start))
        if a.reason == "score_change" and any(
                b.kind == "goal" and b.data.get("side") == side and abs(b.start-a.end) <= 1
                for b in events):
            issues.append(("duplicate_goal", a.start))
        if a.reason in ("keeper_stop", "keeper_parry"):
            if sum(s.data.get("shot") == a.start for s in saves) != 1:
                issues.append(("unpaired_save", a.start))
    for s in saves:
        links = [a for a in attempts if a.start == s.data.get("shot")
                 and a.reason in ("keeper_stop", "keeper_parry") and _side(a) != s.side]
        if len(links) != 1 or links[0].end != s.start:
            issues.append(("unpaired_keeper", s.start))
        if s.slot is None or not analysis.direct[s.start, s.slot]:
            issues.append(("unsupported_keeper", s.start))
    for m in analysis.arrivals:
        if not m.verified and (m.outcome != "unresolved" or any(
                x is not None for x in (m.slot, m.keeper, m.save_at, m.save_end, m.goal_at))):
            issues.append(("anonymous_credit", m.start))
    return issues


def counterfactuals(analysis, candidate):
    """Challenge the same launch while keeping all other measurements fixed."""
    t, b = candidate.start, candidate.end
    track = analysis.track
    identity = analysis.identity
    trace = analysis.trace
    if candidate.data.get("release")=="measured_departure":
        yield from departure_challenges(analysis,candidate)
        return
    if candidate.data.get("optical"):
        yield from optical_challenges(analysis, candidate)
        return

    def audit(action, *, altered=None, markers=None, native=trace, obs=analysis.obs):
        rows = shots.detect(altered or track, identity.direction, trace=native, keeper=analysis.keeper,
                            observations=obs if ("camera_carry" in candidate.data
                                                 or "acceleration" in candidate.data) else None,
                            finishes=analysis.finishes if markers is None else markers)
        leaked = any(r.verified and r.side == candidate.side and r.slot == candidate.slot
                     and abs(r.start-t) <= 1 and abs(r.end-b) <= 1 for r in rows)
        return action, leaked

    source = track.source.copy()
    source[t, candidate.slot] = ESTIMATE
    yield audit("withhold_foot", altered=replace(track, source=source))
    flags = track.flags.copy()
    flags[(t+b+1)//2] |= CUT
    yield audit("insert_cut", altered=replace(track, flags=flags))
    disputed = track.disputes.copy()
    disputed[b] |= 1 << 22
    yield audit("dispute_arrival", altered=replace(track, disputes=disputed))
    if candidate.goal_at is not None:
        yield audit("withhold_board", markers=[])
    if candidate.keeper is not None:
        source = track.source.copy()
        source[b, candidate.keeper] = ESTIMATE
        yield audit("withhold_keeper", altered=replace(track, source=source))
    if candidate.data.get("one_touch"):
        yield audit("withhold_exposures", native=None, obs=None)
    if "acceleration" in candidate.data:
        yield "acceleration_replay",not audit("intact")[1]
        original=analysis.obs or trace.peaks
        def replay(raw):
            if analysis.obs is None:
                return replace(trace,peaks=raw),None
            return trace,raw
        q,j=candidate.data["acceleration"]["contact"]
        ball=original.ball.copy()
        ball[q+1:q+7]=0
        trial,obs=replay(replace(original,ball=ball))
        yield audit("acceleration_no_leg",native=trial,obs=obs)
        feet=original.bodies.copy()
        feet[q//(2 if analysis.optical.legacy else 5),j]=0
        raw=replace(original,bodies=feet)
        if not analysis.optical.legacy:
            raw=replace(raw,contact_feet=None)
        trial,obs=replay(raw)
        yield audit("acceleration_no_foot",native=trial,obs=obs)
        owners=trace.owner.copy()
        owners[q]=11*(1-candidate.side)
        yield audit("acceleration_rival",native=replace(trace,owner=owners))
    if candidate.data.get("camera_carry"):
        yield audit("withhold_camera", obs=None)


def optical_challenges(analysis, candidate):
    """Remove evidence from a copy, keeping all other optical proposals fixed."""
    source = analysis.obs or getattr(analysis.trace, "peaks", None)
    if source is None or analysis.optical is None:
        raise ValueError("Unbound optical attempt")
    t, b = candidate.start, candidate.end
    def replay(**changes):
        view = copy(analysis)
        view.arrivals = [m for m in analysis.arrivals if not m.data.get("optical")]
        for key, value in changes.items():
            setattr(view, key, value)
        matched, team = optical_attempts.read(view, source, view.optical, analysis.score)
        return any(r.slot == candidate.slot and r.side == candidate.side and r.start == t
                   and abs(r.end-b) <= 1 and r.outcome == candidate.outcome for r in (*matched, *team))

    yield "withhold_bearing", replay(threats=())
    split = analysis.groups.copy()
    split[(t+b+1)//2:] += 1
    yield "insert_cut", replay(groups=split)
    if candidate.slot is not None:
        seen = analysis.direct.copy()
        seen[t, candidate.slot] = False
        yield "withhold_foot", replay(direct=seen)
    if candidate.goal_at is not None or candidate.reason == "attempt_without_goal":
        yield "withhold_board", replay(finishes=[])


def departure_challenges(analysis,candidate):
    """Rebuild the competing paths after perturbing the raw exposures."""
    source=analysis.obs or getattr(analysis.trace,"peaks",None)
    if source is None or analysis.optical is None:
        raise ValueError("Missing departure inputs")
    t,b=candidate.start,candidate.end
    kick,= [k for k,m in analysis.departures if m is candidate]
    v=copy(analysis)
    v.arrivals=[m for m in v.arrivals if m.data.get("release")!="measured_departure"]
    v.team_attempts=tuple(m for m in v.team_attempts if m.data.get("release")!="measured_departure")

    def replay(raw=None,**changes):
        w=copy(v)
        for key,value in changes.items():
            setattr(w,key,value)
        opt=analysis.optical if raw is None else goal_motion.bearings(w.track,raw)[0]
        bank=source if raw is None else raw
        cuts=optical_release.proposals(w,bank,opt)
        return [m for _,m in optical_release.assess(w,bank,opt,cuts)
                if m.side==candidate.side and abs(m.start-t)<=1]

    yield "departure_replay",replay()!=[candidate]
    groups=v.groups.copy()
    groups[t+1:]+=1
    yield "departure_cut",bool(replay(groups=groups))
    stops=v.contact.copy()
    stops[t+1]=11*(1-candidate.side)
    yield "departure_rival_control",bool(replay(contact=stops))
    bank=source.ball.copy()
    bank[5*t:5*(b+1)]=0
    yield "departure_suppressed_peaks",bool(replay(replace(source,ball=bank)))
    bank=source.bodies.copy()
    start=max(0,5*t-10)
    end=5*t+9
    if analysis.optical.legacy:
        bank[start//2:(end+1)//2]=0
        raw=replace(source,bodies=bank)
    else:
        bank[start//5:(end+4)//5]=0
        raw=replace(source,bodies=bank,contact_feet=None)
    yield "departure_no_boot",bool(replay(raw))
    if candidate.slot is not None:
        seen=v.direct.copy()
        seen[t,candidate.slot]=False
        yield "departure_no_actor",any(m.slot is not None for m in replay(direct=seen))
    if candidate.goal_at is not None or candidate.reason=="attempt_without_goal":
        unknown=replay(finishes=[],score=None)
        yield "departure_outcome_blind",(len(unknown)!=1 or unknown[0].outcome!="unresolved"
                 or unknown[0].slot!=candidate.slot or unknown[0].data["departure"]!=kick.audit())
    if candidate.keeper is not None:
        def credit(rows):
            return any(m.keeper is not None or m.reason=="keeper_parry" for m in rows)
        seen=v.direct.copy()
        seen[b,candidate.keeper]=False
        yield "deflection_no_keeper",credit(replay(direct=seen))
        bank=source.ball.copy()
        u=candidate.data["deflection"]["impact"][0]
        bank[u+1:u+24]=0
        yield "deflection_no_exit",credit(replay(replace(source,ball=bank)))
        bank=source.bodies.copy()
        for q,j in candidate.data["deflection"]["body"]:
            if analysis.optical.legacy or q%5==2:
                bank[q//(2 if analysis.optical.legacy else 5),j,2]=36.
        raw=replace(source,bodies=bank) if analysis.optical.legacy else replace(source,bodies=bank,contact_feet=None)
        yield "deflection_no_dive",credit(replay(raw))
        yield "deflection_late_score",credit(replay(finishes=[dict(at=b+2,side=candidate.side,display="1-0")]))
    if "restart" in candidate.data:
        proof=candidate.data["restart"]
        def attributed(rows):
            # Withholding the restart must leave the original attempt
            # unresolved with its original actor and departure.
            return (len(rows)!=1 or rows[0].outcome!="unresolved" or rows[0].slot!=candidate.slot
                    or rows[0].data.get("departure")!=kick.audit() or "restart" in rows[0].data)
        bank=source.ball.copy()
        bank[5*(b+2):5*(proof["last"]+1)]=0
        yield "restart_no_ball",attributed(replay(replace(source,ball=bank)))
        bank=source.radar.copy()
        stride=5 if analysis.optical.legacy else 1
        bank[stride*(b+2):stride*(proof["last"]+1)]=0
        yield "restart_no_hud",attributed(replay(replace(source,radar=bank)))
        bank=source.bodies.copy()
        step=2 if analysis.optical.legacy else 5
        bank[5*(b+2)//step:5*(proof["last"]+3)//step]=0
        raw=replace(source,bodies=bank) if analysis.optical.legacy else replace(source,bodies=bank,contact_feet=None)
        yield "restart_no_taker",attributed(replay(raw))
        groups=v.groups.copy()
        groups[b+2:]+=1
        yield "restart_cut",attributed(replay(groups=groups))
        stops=v.contact.copy()
        stops[b+1]=11*(1-candidate.side)
        yield "restart_touch",attributed(replay(contact=stops))
        times=v.seconds.copy()
        times[proof["first"]:]+=.03
        yield "restart_clock",attributed(replay(seconds=times))
        yield "restart_score",any("restart" in m.data for m in replay(
                 finishes=[dict(at=b+9,side=1-candidate.side,display="0-1")]))
    if analysis.optical.legacy:
        times=source.timestamps.copy()
        times[kick.hit.boot[0]]+=1./30.
        raw=replace(source,timestamps=times)
    else:
        pts=source.pts.copy()
        pts[5*t+2]=analysis.track.pts[t]+1
        raw=replace(source,pts=pts)
    try:
        replay(raw)
    except ValueError as exc:
        if str(exc) not in ("Invalid archive exposure clock","Invalid camera exposure alignment"):
            raise
        yield "departure_wrong_clock",False
    else:
        yield "departure_wrong_clock",True


def _events(analysis, include):
    # All replay inputs are shared read-only. Each pass gets an independent
    # mutable possession history, creator map and finish ledger.
    view = copy(analysis)
    view.arrivals = analysis.arrivals if include else []
    if not include:
        view.team_attempts = ()
        view.threats = ()
        view.departures = ()
    for name in ("events", "last_duel", "last_run", "changes", "provider", "countdown",
                 "goals", "contact"):
        setattr(view, name, getattr(analysis, name).copy())
    return view.build()


def short_challenges(analysis,event):
    """Replay terminal close strikes, including the path outside the motion ledger."""
    if not _optical_team(analysis,event):
        yield "unbound_close_release",True
        return
    t,b,side=event.start,event.end,_side(event)
    hit,=[h for h in analysis.threats if h.side==side and h.first==t and abs(h.last-b)<=1
          and h.audit()==event.data["optical"]]

    def replay(**changes):
        v=copy(analysis)
        for key,value in changes.items():
            setattr(v,key,value)
        return [r for r in _events(v, True) if r.kind=="shot" and _side(r)==side
                and abs(r.start-t)<=1 and abs(r.end-b)<=1
                and r.data.get("release")=="close_body_and_path"]

    def changed(**kw):
        return tuple(replace(h,**kw) if h is hit else h for h in analysis.threats)

    # First verify that the unmodified reader can actually reproduce it.
    original=replay()
    yield "short_replay",len(original)!=1 or original[0].outcome!=event.outcome
    yield "short_missing_boot",bool(replay(threats=changed(boot=None)))
    yield "short_registration",bool(replay(threats=changed(motion=replace(hit.motion,registered=False))))
    split=analysis.groups.copy()
    split[t+1:]+=1
    yield "short_cut",bool(replay(groups=split))
    stops=analysis.contact.copy()
    stops[t+1]=11*(1-side)
    yield "short_second_contact",bool(replay(contact=stops))
    # A missing scoreboard must only change the verdict. It cannot
    # remove the physical launch or introduce a goal or personal duty.
    track=replace(analysis.track,meta={**analysis.track.meta,"board":{}})
    unlabelled=replay(track=track,finishes=(),score=None)
    yield "short_no_score", (len(unlabelled)!=1 or unlabelled[0].outcome!="unresolved"
                             or not _optical_team(analysis,unlabelled[0]))
    source=analysis.obs or getattr(analysis.trace,"peaks",None)
    if source is None or analysis.optical is None:
        raise ValueError("No source exposures for short strike replay")
    # Delete the measured path from the bank itself. Do not mask an
    # already chosen proposal and then count that as a detector test.
    bank=source.ball.copy()
    bank[5*t:5*(b+1)]=0
    def proposals(raw):
        return strikes.proposals(analysis.track,raw,analysis.identity.direction,
                                 trace=analysis.trace)[1]
    yield "short_no_exposures",bool(replay(threats=proposals(replace(source,ball=bank))))
    if analysis.optical.legacy:
        times=source.timestamps.copy()
        times[hit.boot[0]]+=1./30.
        bad=replace(source,timestamps=times)
    else:
        pts=source.pts.copy()
        pts[5*t+2]=analysis.track.pts[t]+1
        bad=replace(source,pts=pts)
    try:
        proposals(bad)
    except ValueError as exc:
        if str(exc) not in ("Invalid archive exposure clock","Invalid camera exposure alignment"):
            raise
        yield "short_wrong_clock",False
    else:
        yield "short_wrong_clock",True


def spell_challenges(analysis,event):
    """Reconstruct a controlled release, then remove each witness."""
    t,b,j=event.start,event.end,event.slot
    sign=analysis.sign(t,j//11)
    spell,=[s for s in analysis.spells if s.last==t and s.slot==j]
    original=event.data["observed_kick"]
    source=analysis.obs or analysis.trace.peaks

    def replay(raw=source,**kwargs):
        trial=copy(analysis)
        for key,value in kwargs.items():
            setattr(trial,key,value)
        intent=shots.controlled(trial,spell,sign,b)
        if intent is None:
            return
        view=goal_motion._view(trial.track,raw)
        return shot_evidence.observed_kick(trial,spell,intent,sign,source=raw,view=view)

    yield "spell_replay",replay()!=original
    bank=source.ball.copy()
    bank[5*t:5*(t+2)]=0
    yield "spell_no_path",bool(replay(replace(source,ball=bank)))
    bank=source.bodies.copy()
    stride=2 if analysis.optical.legacy else 5
    bank[max(0,5*t-10)//stride:5*(t+2)//stride]=0
    changed=replace(source,bodies=bank)
    if not analysis.optical.legacy:
        changed=replace(changed,contact_feet=None)
    yield "spell_no_foot",bool(replay(changed))
    owner=analysis.trace.owner.copy()
    owner[5*t:5*t+6]=11*(1-j//11)
    yield "spell_rival",bool(replay(trace=replace(analysis.trace,owner=owner)))
    groups=analysis.groups.copy()
    groups[t+1:]+=1
    yield "spell_cut",bool(replay(groups=groups))
    seconds=analysis.seconds.copy()
    seconds[t]+=.02
    yield "spell_time",bool(replay(seconds=seconds))
    blank=copy(analysis)
    blank.finishes=[]
    blank.score=None
    yield "spell_without_ledger",(replay(finishes=[],score=None)!=original
                                  or shot_evidence.ruled_out(blank,t,b))


# Retrospective development regressions from timestamped source checks.
# These are never training inputs, a recall denominator or a blind judgement.
_NEGATIVES={
    1654206: ((1285,"interception"),(3863,"relay")),
    1654215: ((1672,"interception"),),
    1664549: ((4136,"interception"),),
    1658000: ((3348,"held_delivery"),),
    1654178: ((2638,"turn"),),
    1664572: ((5311,"high_delivery"),),
    1664610: ((5346,"competing_boot"),),
}


def source_regressions(mid,events):
    for t,why in _NEGATIVES.get(mid,()):
        nearby=[e for e in events if e.kind=="shot" and abs(e.start-t)<=1]
        if why=="held_delivery":
            failed=any(e.reason=="blocked" for e in nearby) or any(
                e.kind=="block" and abs(e.data.get("shot",-10)-t)<=1 for e in events)
        elif why=="competing_boot":
            failed=any(e.slot is not None or "actor" in e.credits for e in nearby)
        elif why=="high_delivery":
            failed=any(e.outcome!="unresolved" for e in nearby)
        else:
            failed=bool(nearby)
        yield why,t,failed


def _archive(folder, ctx, sensor_root=None):
    archive = read_archive(ctx, folder / str(ctx["mid"]))
    d, track = archive.data, archive.track
    identity = Attribution(track, archive.roster, archive.cues)
    trace = None
    if sensor_root is not None:
        from .scouting.archive_motion import optional
        trace, _ = optional(sensor_root, archive.record["revision"], track, d, peaks=True)
        if trace is None or trace.peaks is None:
            raise ValueError("Missing authenticated source observations")
    return Analyse(track, identity, historic=d.get("control"), finishes=d["tactics"].get("finishes", ()),
                   orientation=archive.summary["orientation"], archive_trace=trace, score=ctx["score"])


def _fresh(tracks, sensors, ctx):
    name = f'{ctx["mid"]}.npz'
    track, obs = Timeline.load(tracks / name), Observations.load(sensors / name)
    if (ctx["mid"] != track.meta["match_id"] or any(
            obs.meta.get(key) != track.meta.get(key) for key in ("match_id", "vod", "start_us"))
            or len(track.pts) != len(obs.live)):
        raise ValueError("Match or clock mismatch")
    track.meta["board"] = obs.meta.get("board", {})
    orientation, cues, _ = bind(track, obs, ctx)
    identity = Attribution(track, lineup(ctx, orientation) if orientation is not None else {}, cues)
    return Analyse(track, identity, finishes=finishes(track, orientation),
                   orientation=orientation, observations=obs, score=ctx["score"])


def measure(analysis, ctx, challenge):
    before, after = (_events(analysis, enabled) for enabled in (False, True))
    counts = Counter()
    verified = [m for m in (*analysis.arrivals, *analysis.team_attempts) if m.verified]
    short=[e for e in after if e.kind=="shot" and e.data.get("release")=="close_body_and_path"]
    supported=[e for e in after if e.kind=="shot" and "observed_kick" in e.data]
    counts["corroborated_spells"]=len(supported)
    counts["short_launches"]=len(short)
    counts["measured_departures"]=len(analysis.departures)
    counts.update("motion_"+m.reason for m in verified)
    counts.update("review_"+m.reason for m in analysis.arrivals if not m.verified)
    counts["verified"] = len(verified)
    counts["native_one_touch"] = sum(bool(m.data.get("one_touch")) for m in verified)
    counts["optical"] = sum(bool(m.data.get("optical")) for m in verified)
    counts["camera_carry"] = sum(bool(m.data.get("camera_carry")) for m in verified)
    counts["withheld_actor"] = sum(bool(m.data.get("actor_withheld")) for m in verified)
    counts["rebound"] = sum(m.data.get("rebound", False) for m in verified)
    counts["score_markers"] = len(analysis.finishes)
    for name, result in (("before", before), ("after", after)):
        counts[name+"_duty_vetoes"] = reconcile_finishes(ctx, result)
        counts.update(name+"_"+e.reason for e in result if e.kind == "shot")
        counts[name+"_resolved"] = sum(e.kind == "shot" and e.outcome != "unresolved" for e in result)
        counts[name+"_saves"] = sum(e.kind == "save" for e in result)
        counts[name+"_actor_credits"] = sum(
            e.kind == "shot" and e.outcome != "unresolved" and "actor" in e.credits for e in result)
    issues = problems(analysis, after)
    counts.update("issue_"+reason for reason, _ in issues)
    if challenge:
        for m,test in ([(m,counterfactuals) for m in verified]+[(m,short_challenges) for m in short]
                       +[(m,spell_challenges) for m in supported]):
            for name, leaked in test(analysis, m):
                counts["challenges"] += 1
                counts["challenge_"+name] += 1
                if leaked:
                    counts["leaks"] += 1
                    issues.append(("leak_"+name, m.start))
    if analysis.optical is not None and analysis.optical.legacy:
        for name,t,failed in source_regressions(ctx["mid"],after):
            counts["source_regressions"]+=1
            if failed:
                issues.append(("source_"+name,t))

    def evidence(rows):
        return [(e.kind, e.start, e.end, e.slot, e.reason, "actor" in e.credits)
                for e in rows if e.kind in ("shot", "goal", "save")]

    return dict(counts=dict(counts), arrivals=[asdict(m) for m in (*analysis.arrivals, *analysis.team_attempts)],
                before=evidence(before), after=evidence(after), issues=issues)


def run(name, tracks, sensors, cohort="both", only=None, challenge=True, folder=DEFAULT,
        *, with_motion=False):
    root = folder.resolve(strict=True)
    reports = root.parent / "attribution-20261214/design/data/scouting-evidence"
    out = root / name
    if not name or out.resolve().parent != root:
        raise ValueError("Choose a new private benchmark directory")
    out.mkdir()
    groups = {}
    started = time.monotonic()
    with threadpool_limits(limits=1), closing(connect(root/"publishing/vpg_intelligence.sqlite",
                                                     read_only=True)) as db:
        for kind in ("archive", "fresh"):
            if cohort not in ("both", kind):
                continue
            if kind == "archive":
                ids = sorted(int(p.parent.name) for p in reports.glob("*/refresh.json"))
            else:
                ids = sorted(int(p.stem) for p in (root/tracks).glob("*.npz"))
            total, rows = Counter(), {}
            for mid in ids:
                if mid == 1658021:
                    raise ValueError("Excluded match")
                if only and mid not in only:
                    continue
                ctx = context(db, mid)
                motion = reports.parent.parent.parent/"automatic/data" if with_motion else None
                view = (_archive(reports, ctx, motion) if kind == "archive"
                        else _fresh(root/tracks, root/sensors, ctx))
                rows[mid] = measure(view, ctx, challenge)
                total.update(rows[mid]["counts"])
                total["matches"] += 1
                print(kind, mid, "verified", rows[mid]["counts"]["verified"],
                      "issues", rows[mid]["issues"], flush=True)
            if not rows or (not only and len(rows) != (17 if kind == "archive" else 7)):
                raise ValueError("Unexpected evaluation cohort")
            groups[kind] = dict(totals=dict(total), fixtures=rows)
            print(kind, json.dumps(dict(total)), flush=True)
    result = dict(cohorts=groups, seconds=round(time.monotonic()-started, 3),
                  tracks=tracks, sensors=sensors, challenge=challenge, with_motion=with_motion)
    (out/"result.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    if any(v["issues"] for g in groups.values() for v in g["fixtures"].values()):
        raise AssertionError("Shot replay found a contradiction or an evidence leak")
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--name", required=True)
    cli.add_argument("--tracks", default="fresh08b")
    cli.add_argument("--sensors", default="full08")
    cli.add_argument("--cohort", choices=("both", "archive", "fresh"), default="both")
    cli.add_argument("--only", type=int, action="append")
    cli.add_argument("--no-challenge", action="store_true")
    cli.add_argument("--with-motion", action="store_true",
                     help="Verify and replay the archive body and ball sensor bank")
    args = cli.parse_args()
    run(args.name, args.tracks, args.sensors, args.cohort, args.only, not args.no_challenge,
        with_motion=args.with_motion)

