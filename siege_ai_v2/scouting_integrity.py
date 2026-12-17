"""Reconcile released player examples with the original indexed observations.

These checks are deterministic consistency checks. They cannot establish that
an OCR reading identified the right person. That requires an independent view.
"""
from collections import Counter
import json

from .scouting_benchmark import decisions
from .scouting_context import scoreboard, observed_path
from .scouting_details import contact, reading, TEXT_CUES, flight_context, flight_links
from .scouting_identity import fragments
from .scouting_observation import Evidence, MatchClock
from .scouting_pitch import Pitch
from .scouting_scout import location, totals
from .scouting_summary import load as load_summary


def validate(data, doc, summary):
    t = doc["tactics"]
    c = doc["control"]
    frames = data["frames"]
    mid = doc["id"]
    clubs = [doc["match"][s+"_team"] for s in ("home", "away")]
    final = [doc["match"][s+"_score"] for s in ("home", "away")]
    sides = {p["uid"]: clubs.index(p["club"]) for p in doc["players"]}
    compass = t["orientation"]
    def require(ok, label):
        if not ok:
            raise ValueError(f"{mid} invalid {label}")
    require(summary and summary["fixture"]==mid and summary["revision"]==doc["revision"]
            and summary["publication"] is False and summary["schema"]>=3, "player summary")
    require(len(sides)==22 and set(summary["players"])==set(map(str,sides)), "account roster")
    require(compass==doc["nameplates"]["orientation"] and compass==summary["orientation"], "side assignment")
    require((str(doc["vod"]),doc["start"],len(doc["frames"]))==
            (str(data["vod"]),data["start"],len(frames)), "source time")
    people = Evidence(frames,doc["nameplates"],sides)
    held = set(doc["nameplates"].get("withdrawn",()))
    require(held=={int(u) for u,card in summary["players"].items() if card.get("withdrawn")}
            and all(not people.by_uid[u] for u in held), "withdrawn identity")
    pitch = Pitch(frames,c,fragments(frames))
    clock = MatchClock([(t/6,v) for t,v in c.get("clock_anchors",())],len(frames))
    counts = Counter()
    if "focus" in t:
        from .scouting_focus import collect
        rebuilt=collect(pitch,c,people,t,clock,doc["players"],held)
        require(t["focus"]==rebuilt and summary.get("focus")=={k:rebuilt[k] for k in ("version","model")},
                "observations and training examples")
        for uid,card in summary["players"].items():
            obs=rebuilt["people"].get(uid)
            require(card.get("focus")==obs, "scoped player observations")
            if not obs:
                continue
            require(int(uid) not in held, "withdrawn player observations")
            known=set()
            for key,ok,at,slot,tick,first,last,cue,offset,*point in obs["events"]:
                require(0<=at<len(frames) and 0<=slot<22 and slot//11^compass==card["side"]
                        and 0<=first<=tick<=last<len(frames) and pitch.direct[tick,slot]
                        and ok in (0,1) and (key,at) not in known, "unsupported event")
                known.add((key,at))
                counts["role_events"]+=1
            for item in obs["major"]:
                require(0<=item["start"]<=item["at"]<item["end"]<len(frames)
                        and item["slot"]//11^compass==card["side"]
                        and people.by_uid[int(uid)].get(item["at"],(None,))[0]==item["slot"],
                        "unsupported highlight")
                counts["major_events"]+=1
    else:
        require(not summary.get("focus") and not any(card.get("focus") for card in summary["players"].values()),
                "unexpected player observations")
    spells = c["spells"]
    flights = flight_links(pitch, spells, t["aerials"], t["moments"])
    starts = {s["start"]:i for i,s in enumerate(spells)}
    edges = {starts[e["start"]]:e for e in c["edges"]}
    require(len(edges)==len(c["edges"]), "duplicate edge")
    contacts = list(decisions(doc,scope="exchange"))
    counts["exchanges"] = len(contacts)
    counts["transfers"] = sum(x["outcome"]=="transfer" for x in contacts)
    counts["changes"] = sum(x["outcome"]=="change" for x in contacts)
    counts["two_contact_candidates"] = sum(x["actor"] is not None and x["receiver"] is not None for x in contacts)
    for i,edge in edges.items():
        require(i+1<len(spells) and edge.get("i",i)==i and
                spells[i]["slot"]==edge["source"] and spells[i+1]["slot"]==edge["target"] and
                spells[i]["last"]==edge["release"] and spells[i+1]["first"]==edge["received"] and
                spells[i]["segment"]==spells[i+1]["segment"]==edge["segment"], "exchange boundary")
        proofs = edge.get("candidates",{})
        if edge["result"] not in ("change","transfer"):
            require(not proofs, "unresolved credit")
            if edge.get("via"):
                counts["indirect_exchanges"]+=1
            continue
        actor = contact(pitch,people,spells[i],edge["release"])
        receiver = contact(pitch,people,spells[i+1],edge["received"])
        if actor and receiver and actor["uid"]==receiver["uid"]:
            actor = receiver = None
        require(proofs=={key:value for key,value in (("actor",actor),("receiver",receiver)) if value},
                "receiver or actor evidence")
    control_at = {(s["first"],s["slot"]):s for s in spells if s["eligible"] and s["measured_first"]}
    require(set(t["profiles"])<=set(t["details"])<=set(summary["players"]), "unbound detail")
    for p in doc["players"]:
        uid,side = p["uid"],sides[p["uid"]]
        card = summary["players"][str(uid)]
        detail = t["details"].get(str(uid))
        profile = t["profiles"].get(str(uid))
        require((card["name"],card["side"],card["role"])==(p["username"],side,p["position"]), "role")
        require(card.get("detail")==detail, "summary and replay disagree")
        require(card["sample"]==(profile["counts"] if profile else None), "sample counts")
        if not detail:
            require(not card["count"], "missing detail")
            continue
        require(detail["state"]=="candidate" and detail["version"]==1, "approval state")
        points = {r["id"]:r for r in profile["points"]} if profile else {}
        require(len(detail["actions"])==len(points) and
                {r["id"] for r in detail["actions"]}==set(points), "action set")
        require(all(e["id"] in points for e in card["top"]), "featured action")
        if profile:
            require(totals(detail["actions"])==profile["counts"], "denominator")
        require(compass in (0,1), "unknown team")
        def timing(row):
            a = row["at"]
            score = scoreboard(doc.get("scoreboard") or [],final,a)
            require(row.get("score")==([score[side],score[1-side]] if score is not None else None), "score state")
            require(row["clock"]==clock.at(a), "action clock")
        seen=set()
        for row in detail["actions"]:
            marker = points[row["id"]]
            note = t["moments"][row["id"]]
            slot,at = note["slot"],row["at"]
            require(row["uid"]==uid==note["person"]["uid"] and at==note["at"]
                    and note["spell"]==row["spell"] and slot//11^compass==side, "person or contact")
            key = row["spell"],slot,row["group"]=="control"
            require(key not in seen, "duplicate action")
            seen.add(key)
            require(all(row[k]==v for k,v in marker.items()), "marker")
            require(row["point"]==location(pitch,slot,at,slot//11), "marker coordinates")
            require(row["proof"]==reading(pitch,people,slot,at,note["person"]), "identity evidence")
            proof = row["proof"]
            require(proof["textAt"]==(proof["offset"]==0 and proof["cue"] in TEXT_CUES), "direct text")
            timing(row)
            counts["cue_at_action"]+=int(proof["offset"]==0)
            counts["text_at_action"]+=int(proof["textAt"])
            counts[row["group"]+"_examples"]+=1
            if row["group"]!="control":
                continue
            edge=edges.get(row["spell"])
            i = row["spell"]
            context = flight_context(pitch,spells[i],row,flights.get(i,{}))
            for kind in ("beforeFlight","afterFlight"):
                require(row.get(kind)==context.get(kind),"aerial context")
                if kind in context:
                    leg = context[kind]
                    peak = leg["peak"]
                    note = t["moments"][leg["id"]]
                    require(note["kind"]=="flight" and note["at"]==peak and
                            leg["apex"]==round(float(frames[peak]["flight3d"]["z"]),1),"flight link")
                    counts[kind]+=1
            result=row["outcome"]
            counts["next_"+result]+=1
            if result!="unclear":
                require(edge and not edge.get("via") and edge["source"]==slot and
                        edge["result"]=={"teammate":"transfer","opponent":"change"}[result] and
                        pitch.connected(at,edge["release"],slot), "direct credit")
            if row.get("partner") is not None:
                pair=edge.get("candidates",{}) if edge else {}
                require(result=="teammate" and pair.get("actor",{}).get("uid")==uid and
                        pair.get("receiver",{}).get("uid")==row["partner"] and
                        sides[row["partner"]]==side and row["partner"]!=uid,"personal partnership")
                counts["suggested_partners"]+=1
        positions=set()
        for r in detail["positions"]:
            at,k,carrier=r["at"],r["slot"],r["carrierSlot"]
            require((at,carrier) in control_at and (at,k) not in positions and k!=carrier and
                    k//11^compass==side and pitch.direct[at,k] and pitch.direct[at,carrier],
                    "off-ball sample")
            positions.add((at,k))
            require(r["phase"]==("support" if carrier//11==k//11 else "defence"),"off-ball phase")
            require(r["point"]==location(pitch,k,at,k//11) and
                    r["carrier"]==location(pitch,carrier,at,k//11), "off-ball coordinates")
            evidence=reading(pitch,people,k,at,dict(uid=uid,source=r["cue"],first=r["first"],last=r["last"]))
            require(evidence and evidence["offset"]==0 and evidence["readings"]==r["readings"],"off-ball cue")
            if r["id"] is not None:
                e=t["moments"][r["id"]]
                require(e["slot"]==carrier and e["start"]<=at<e["end"],"off-ball link")
                counts["off_ball_links"]+=1
            counts["off_ball_samples"]+=1
            follow = observed_path(pitch,people,uid,k,carrier,at)
            require(all(r.get(name)==(follow or {}).get(name)
                        for name in ("path","advance","approach","advanced","dropped","approached")),
                    "response trajectory")
            counts["measured_paths"]+=bool(follow)
            if r.get("trigger"):
                counts["movement_opportunities"]+=1
                counts["movement_paths"]+=bool(follow)
                counts["movement_measured"]+=int(r["response"]!="unobserved")
            timing(r)
    return dict(counts)


def reconcile(database, data, doc):
    from .scouting_withdrawals import active
    expected=set(active(database,doc["id"])) & {p["uid"] for p in doc["players"]}
    if expected!=set(doc["nameplates"].get("withdrawn",())):
        raise ValueError("a local withdrawal has not been applied")
    folder=database.parent/"scouting-evidence"/str(doc["id"])
    record=json.loads((folder/"refresh.json").read_bytes())
    summary=load_summary(folder,record)
    return validate(data,doc,summary)
