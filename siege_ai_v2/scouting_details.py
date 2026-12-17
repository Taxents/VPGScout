"""Event-bound evidence for player reports. All identity links stay provisional.

A personal example, a control with a candidate name at the contact and an
off-ball position at someone else's first touch are different observations.
None of them supplies minutes, pass attempts, responsibility or a grade.
"""
from collections import defaultdict
from math import dist

from .scouting_actions import DIRECT
from .scouting_scout import location


VERSION = 1
TEXT_CUES = ("handle", "shirt", "text", "nickname")


def reading(pitch, people, slot, tick, person):
    """Check the selected cue itself, including the path from cue to marker."""
    if not person:
        return
    uid, source = person["uid"], person["source"]
    first, last = person["first"], person["last"]
    a, b = min(first, tick), max(last, tick)
    if first > last or not pitch.connected(a, b, slot):
        return
    stamps = []
    for t in range(a, b+1):
        if (t, slot) in people.disputes:
            return
        hit = people.by_slot[slot].get(t)
        if not hit:
            continue
        if hit[0] != uid:
            return
        if (first <= t <= last or t == tick) and source in hit[1]:
            stamps.append(t)
    if len(stamps) < 2:
        return
    nearest = min(stamps, key=lambda x: (abs(x-tick), x))
    return dict(cue=source, readings=len(stamps), offset=nearest-tick,
                textAt=nearest == tick and source in TEXT_CUES,
                first=stamps[0], last=stamps[-1], direct=bool(pitch.direct[tick, slot]))


def contact(pitch, people, spell, tick):
    """Bind each end independently. Never propagate a name from the other end."""
    k = spell["slot"]
    if not spell["eligible"] or not pitch.direct[tick, k] or (
            pitch.frames[tick]["ball"][2] not in DIRECT):
        return
    if not ((tick == spell["first"] and spell["measured_first"]) or
            (tick == spell["last"] and spell["measured_last"])):
        return
    # Prefer the same role window as the displayed control. Short redirects
    # may have observations one frame outside the control itself.
    from .scouting_moments import point_context
    p = point_context(pitch, people, spell)
    proof = reading(pitch, people, k, tick, p)
    if not proof or proof["offset"] != 0:
        return
    return dict(uid=p["uid"], tick=tick, slot=k, state="candidate", **proof)


def bind_exchanges(pitch, control, people):
    spells = control["spells"]
    for e in control["edges"]:
        e.pop("candidates", None)
        if e["result"] not in ("transfer", "change"):
            continue
        i = e["i"]
        if not 0 <= i < len(spells)-1:
            raise ValueError("unbound exchange candidate")
        a, b = spells[i:i+2]
        if (a["slot"] != e["source"] or b["slot"] != e["target"] or
                a["last"] != e["release"] or b["first"] != e["received"] or
                a["segment"] != b["segment"] or not pitch.continuous(a["last"], b["first"])):
            raise ValueError("exchange endpoints do not share a segment")
        actor = contact(pitch, people, a, a["last"])
        receiver = contact(pitch, people, b, b["first"])
        if actor and receiver and actor["uid"] == receiver["uid"]:
            continue
        proofs = {key: value for key, value in (("actor", actor), ("receiver", receiver)) if value}
        if proofs:
            e["candidates"] = proofs


def gap(p):
    if p:
        return {key: p[key] for key in ("metres", "state", "relative", "closing")
                if p.get(key) is not None}


def flight_links(pitch, spells, windows, moments):
    """Attach the surrounding flight to a control without assigning a header.

    The exact video moment is the source. Never skip a control, chain through
    a cut or call an earlier teammate the passer on a later aerial contest.
    """
    from bisect import bisect_left
    from .scouting_sequences import flight_peaks
    events = {e["start"]:e for e in moments if e["kind"]=="flight"}
    ends = [s["last"] for s in spells]
    index = defaultdict(dict)
    for window in windows:
        a, b = window["start"], window["end"]
        event = events.get(a)
        if not event or not pitch.continuous(a,b-1):
            continue
        z = [(r.get("flight3d") or {}).get("z") or 0 for r in pitch.frames[a:b]]
        peaks = flight_peaks(z)
        peak = event["at"]
        if (not peaks or not a<=peak<b or z[peak-a]!=max(z)
                or round(float(max(z)),1)!=window["apex"]):
            continue
        path = dict(id=event["id"], start=a, end=b, peak=peak, apex=window["apex"],
                    travel=window["travel"], peaks=len(peaks),
                    partial=z[0]>2 or z[-1]>2)
        i = bisect_left(ends,a)-1
        if i>=0:
            s = spells[i]
            if (s["eligible"] and s["measured_last"] and a-s["last"]<=3
                    and pitch.continuous(s["last"],b-1)
                    and (i+1==len(spells) or spells[i+1]["first"]>=b-1)):
                index[i]["beforeFlight"] = path
        j = window["first"]
        if j is not None and 0<=j<len(spells):
            s = spells[j]
            if (s["eligible"] and s["measured_first"] and b<=s["first"]<=b+5
                    and (j==0 or spells[j-1]["last"]<a)
                    and pitch.continuous(a,s["first"])
                    and any(st["at"]==s["first"] and st["label"]=="Next control"
                            for st in event["steps"])):
                index[j]["afterFlight"] = path
    return index


def flight_context(pitch, spell, row, links):
    selected = {}
    for key, tick in (("beforeFlight",spell["last"]),("afterFlight",spell["first"])):
        if key in links and pitch.connected(min(row["at"],tick),max(row["at"],tick),spell["slot"]):
            selected[key] = links[key]
    return selected


def on_ball(pitch, spells, s, edge, row):
    t, k = row["at"], s["slot"]
    start, end = s["first"], s["last"]
    initial = s["measured_first"] and pitch.connected(start, t, k)
    final = s["measured_last"] and pitch.connected(t, end, k)
    if initial:
        row.update(receipt=gap(s.get("pressure")), zone=s.get("zone"))
    if final:
        row["release"] = gap(s.get("release_pressure"))
        routes = s.get("routes")
        if routes and routes["options"]:
            row["routes"] = dict(tested=len(routes["options"]), clear=routes["clear"],
                                 forward=routes["forward"], sensitive=routes["sensitive"])
    if initial and final:
        row.update(span=end-start, carry=s.get("carry"), contested=bool(s.get("contested")))
    if row["outcome"] == "unclear":
        row["reason"] = ("unlinked last touch" if not final else
                         "no next control" if not edge else edge.get("reason") or edge["result"])
        if final and edge and (via := edge.get("via")) and via["state"] == "possible":
            row["possibleTurn"] = dict(tick=via["tick"], metres=via["metres"], angle=via["angle"],
                                      side="teammate" if via["slot"]//11 == k//11 else "opponent")
        return
    if not final or not edge:
        raise ValueError("outcome without a measured release")
    next_spell = spells[edge["i"]+1]
    row["next"] = gap(next_spell.get("pressure"))
    row["elapsed"] = edge["received"]-end
    proofs = edge.get("candidates", {})
    # A relationship requires a name reading on each of the two contacts.
    if (proofs.get("actor", {}).get("uid") == row["uid"] and proofs.get("receiver")
            and row["outcome"] == "teammate"):
        row["partner"] = proofs["receiver"]["uid"]
        row["partnerCue"] = proofs["receiver"]["cue"]
    if row.get("gain") is not None and edge.get("path"):
        path = edge["path"]
        row.update(route=path["kind"], passed=path.get("opponents_passed"),
                   receiverMove=path.get("receiver_move"))
    if edge.get("route_at_release") and row.get("routes"):
        row["routes"]["selected"] = edge["route_at_release"]["state"]


def off_ball(row, e, movement, defence):
    i, k = e["spell"], e["slot"]
    if e["kind"] in ("wide run", "central outlet"):
        sample = movement.get((i, k, e["kind"]))
        if sample:
            row["movement"] = {key: sample[key] for key in (
                "outcome", "progress", "before", "after", "offer", "own_approach",
                "separation", "lane") if key in sample}
    if e["kind"] in ("close", "cover"):
        sample = defence.get(i)
        if sample and sample["response"] and k == sample["primary" if e["kind"] == "close" else "cover"]:
            response = sample["response"]
            row["defending"] = dict(switched=response["switch"])
            if e["kind"] == "close":
                row["defending"].update(before=sample["distance"], after=response["first_gap"])
            else:
                row["defending"].update(behind=response["remained_behind"], gap=response["cover_gap"])


def positioning(pitch, control, people, moments, clock, context):
    """Sample once at another player's initial control. No trajectory filling.

    The labelled player must have a reading on this very tick, corroborated on
    the same fragment within two ticks. We never infer a person from a slot,
    a lineup position, future participation or the next ball destination.
    """
    from .scouting_context import observed_path
    refs = {}
    for e in moments:
        if e.get("spell") is None:
            continue
        s = control["spells"][e["spell"]]
        if e["slot"] == s["slot"] and e["start"] <= s["first"] < e["end"]:
            refs.setdefault(e["spell"], e["id"])
    found = defaultdict(list)
    for i, s in enumerate(control["spells"]):
        t, carrier = s["first"], s["slot"]
        if (not s["eligible"] or not s["measured_first"] or not pitch.direct[t, carrier]
                or pitch.frames[t]["ball"][2] not in DIRECT):
            continue
        for slot in range(22):
            if slot == carrier or t not in people.by_slot[slot] or not pitch.direct[t, slot]:
                continue
            a, b = max(0, t-2), min(t+2, len(pitch.frames)-1)
            while a < t and not pitch.connected(a, t, slot):
                a += 1
            while b > t and not pitch.connected(t, b, slot):
                b -= 1
            p = people.within(slot, a, b+1)
            proof = reading(pitch, people, slot, t, p)
            if not proof or proof["offset"] != 0:
                continue
            side = slot//11
            xy = location(pitch, slot, t, side)
            ball_holder = location(pitch, carrier, t, side)
            if not xy or not ball_holder:
                continue
            sample = dict(at=t, clock=clock.at(t), id=refs.get(i), cue=p["source"],
                          slot=slot, carrierSlot=carrier, first=proof["first"], last=proof["last"],
                          readings=proof["readings"],
                          phase="support" if carrier//11 == side else "defence",
                          point=xy, carrier=ball_holder, separation=round(dist(xy, ball_holder), 1))
            context.add(pitch, sample, s, i)
            path = observed_path(pitch, people, p["uid"], slot, carrier, t)
            if path:
                sample.update(path)
            elif sample.get("trigger"):
                sample["response"] = "unobserved"
                for key in ("progress", "gapChange", "switch"):
                    sample.pop(key,None)
            found[p["uid"]].append(sample)
    return dict(found)


def attach(pitch, control, people, result, clock):
    bind_exchanges(pitch, control, people)
    moments, spells = result["moments"], control["spells"]
    flights = flight_links(pitch, spells, result.get("aerials", ()), moments)
    edges = {e["start"]: e for e in control["edges"]}
    movement = {(s["spell"], s["slot"], s["kind"]): s for s in result["movement"]["observations"]}
    defence = {d["spell"]: d for d in result["cover"]}
    from .scouting_context import Context
    positions = positioning(pitch, control, people, moments, clock, Context(result, control))
    details = {}
    for uid in sorted(result["profiles"].keys() | positions.keys()):
        rows = []
        for point in result["profiles"].get(uid, {}).get("points", ()):
            event = moments[point["id"]]
            s = spells[event["spell"]]
            proof = reading(pitch, people, event["slot"], point["at"], event["person"])
            if not proof or event["person"]["uid"] != uid:
                raise ValueError("player marker lacks continuous name evidence")
            row = dict(point, uid=uid, spell=event["spell"], phase=event["phase"],
                       title=event["title"], clock=clock.at(point["at"]), proof=proof,
                       tags=event.get("tags", []), clipClock=event["clock"])
            if point["group"] == "control":
                on_ball(pitch, spells, s, edges.get(s["start"]), row)
                row.update(flight_context(pitch, s, row, flights.get(event["spell"],{})))
            else:
                off_ball(row, event, movement, defence)
            rows.append(row)
        details[uid] = dict(version=VERSION, state="candidate", actions=rows,
                            positions=positions.get(uid, []))
    result["details"] = details
