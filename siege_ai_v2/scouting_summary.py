"""Small, hash-bound summaries for desktop search and the multi-match shortlist."""
from collections import Counter,defaultdict
import json
from hashlib import sha256
from pathlib import Path


VERSION=3


def take_examples(notes,n=3):
    """Cover both phases and avoid three copies of the same exchange."""
    chosen=[]
    for note in sorted(notes,key=lambda r:(-r["priority"],r["start"],r["id"])):
        if any(abs(other["start"]-note["start"])<15 or other["kind"]==note["kind"]
               for other in chosen):continue
        chosen.append(note)
        if len(chosen)==n:break
    return [{k:e[k] for k in ("id","start","clock","title","detail","phase","kind","priority")}|
            dict(cue=(e.get("person") or {}).get("source")) for e in chosen]


def searchable(events,club=None):
    """Keep one pinned example and its denominator for each observed play type."""
    groups=defaultdict(list)
    for event in events:
        key=event["title"]
        if club is not None and event["kind"]=="finish":
            key="Goal for" if event["scoring"]==club else "Goal conceded"
        groups[key].append(event)
        for tag in dict.fromkeys(event.get("tags",())):
            if tag!=key:groups[tag].append(event)
    return {title:dict(count=len(group),example=take_examples(group,1)[0])
            for title,group in groups.items()}


def compact(info):
    match=info["match"]
    names=[match["home_team"],match["away_team"]]
    tactics=info.get("tactics") or {}
    control=info.get("control") or {}
    evidence=info.get("nameplates") or {}
    mapping=tactics.get("orientation")
    events=tactics.get("moments",[])
    personal=defaultdict(list)
    by_team=defaultdict(list)
    people={u["uid"]:u for u in info["players"]}
    focus=tactics.get("focus",{})
    observations=focus.get("people",{})
    if set(observations)-set(map(str,people)):
        raise ValueError("unregistered player observation")
    for i,e in enumerate(events):
        if e["id"]!=i or not 0<=e["start"]<e["end"]<=len(info["frames"]):
            raise ValueError("invalid review index")
        uid=(e.get("person") or {}).get("uid")
        if (mapping is None or e["side"] is None) and uid:raise ValueError("no event orientation")
        if e["kind"]=="finish":
            if uid or e.get("scoring") not in (0,1):raise ValueError("invalid score binding")
            for club in (0,1):by_team[club].append(e)
            continue
        if mapping is None or e["side"] is None:continue
        side=mapping^e["side"]
        by_team[side].append(e)
        if uid:
            if uid not in people or people[uid]["club"]!=names[side]:
                raise ValueError("event linked to wrong club")
            personal[uid].append(e)
    clubs=[]
    for side,name in enumerate(names):
        rows=by_team[side]
        team=next((q for q in tactics.get("teams",()) if mapping is not None
                   and q["side"]^mapping==side),None)
        shape=sorted({d["shape"] for d in info.get("diagrams",())
                      if d.get("shape") and d.get("side")==side})
        structure={key:{k:v for k,v in values.items() if k in
                         ("eligible","n","width","length","depth","zones","at")}
                   for key,values in (team or {}).get("structure",{}).items()}
        clubs.append(dict(name=name,count=len(rows),top=take_examples(rows),shapes=shape,
                          phases=dict(Counter(e["phase"] for e in rows)),plays=searchable(rows,side),
                          structure=structure,
                          passes=team["transfer_count"] if team else None,
                          chains=team["chains"] if team else None))
    entries={}
    for uid,p in people.items():
        rows=personal[uid]
        seen=control.get("appearances",{}).get(uid,{})
        lobby=info.get("lobby",{}).get(uid,())
        positions=[r["role"] for r in lobby]
        tags={r["alias"] for r in lobby if r.get("alias")}
        roles={slot["lane"] for d in info.get("diagrams",()) for slot in d["positions"]
               if slot.get("candidate")==uid and slot.get("match") in ("badge","exact")}
        samples=tactics.get("profiles",{})
        profile=samples.get(uid) or samples.get(str(uid))
        if profile and (profile["counts"]["observed"]>len(rows) or any(
                row["id"] not in {e["id"] for e in rows} for row in profile["points"])):
            raise ValueError("invalid player sample")
        entries[uid]=dict(name=p["username"],side=names.index(p["club"]),role=p["position"],
              sample=profile["counts"] if profile else None,
              evidence=p.get("evidence"),positions=sorted(set(positions)),setup=sorted(roles),
              aliases=sorted(tags),ticks=seen.get("samples",0),count=len(rows),top=take_examples(rows),
              phases=dict(Counter(e["phase"] for e in rows)),plays=searchable(rows),
              cues=dict(Counter(e["person"]["source"] for e in rows)))
        details=tactics.get("details",{})
        detail=details.get(uid) or details.get(str(uid))
        observed=observations.get(str(uid))
        if observed:
            if mapping not in (0,1) or any(row[3]//11^mapping!=entries[uid]["side"]
                                           for row in observed["events"]):
                raise ValueError("observation linked to wrong club")
            entries[uid]["focus"]=observed
        if uid in evidence.get("withdrawn",()):
            if observed or detail or rows or profile or seen.get("samples"):
                raise ValueError("withdrawn account still has personal video evidence")
            entries[uid]["withdrawn"]=True
        if detail:
            expected={p["id"]:p for p in (profile or {}).get("points",[])}
            actions=detail["actions"]
            if (detail["version"]!=1 or detail["state"]!="candidate"
                    or len(actions)!=len(expected) or {a["id"] for a in actions}!=set(expected)):
                raise ValueError("unbound player detail")
            for action in actions:
                e=events[action["id"]]
                mate=action.get("partner")
                if (action["uid"]!=uid or action["spell"]!=e["spell"] or action["at"]!=e["at"]
                        or any(action[k]!=v for k,v in expected[action["id"]].items())
                        or mate is not None and (mate==uid or mate not in people
                            or people[mate]["club"]!=p["club"] or action["outcome"]!="teammate")):
                    raise ValueError("player detail does not match the grouped action")
            for sample in detail["positions"]:
                ref=sample["id"]
                if (not 0<=sample["at"]<len(info["frames"]) or sample["slot"]==sample["carrierSlot"]
                        or not 0<=sample["slot"]<22 or not 0<=sample["carrierSlot"]<22
                        or mapping not in (0,1) or sample["slot"]//11^mapping!=entries[uid]["side"]
                        or not sample["first"]<=sample["at"]<=sample["last"]
                        or sample["readings"]<2 or (ref is not None and
                        (not 0<=ref<len(events) or not events[ref]["start"]<=sample["at"]<events[ref]["end"]
                         or events[ref]["slot"]!=sample["carrierSlot"]))):
                    raise ValueError("unbound position sample")
            # A single exchange can have several tactical tags. Feature the
            # same representative action as the pitch map and player counts.
            entries[uid]["top"]=take_examples([events[a["id"]] for a in actions])
            entries[uid]["detail"]=detail
    active=[f for f in info["frames"] if f["live"]]
    def supported(f):
        return f["ball"][2]!=7 and all(p[3]!=7 for side in ("team","other") for p in f[side])
    total=sum(supported(f) for f in active)
    extra={k:focus[k] for k in ("version","model")} if focus else None
    return dict(schema=VERSION,fixture=info["id"],revision=info["revision"],vod=info["vod"],focus=extra,
                start=info["start"],date=match["kickoff_utc"][:10],
                score=[match["home_score"],match["away_score"]],fps=info["fps"],
                players=entries,clubs=clubs,orientation=mapping,
                moments=len(events),with_player=sum(len(x) for x in personal.values()),
                complete=total,live=len(active),publication=False)


def save(folder,info):
    raw=json.dumps(compact(info),ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    staging=folder/"insights.partial"
    staging.write_bytes(raw)
    staging.replace(folder/"insights.json")


def load(folder,manifest):
    expected=manifest.get("files",{}).get("insights.json")
    if not expected:return
    raw=(Path(folder)/"insights.json").read_bytes()
    item=json.loads(raw)
    if (sha256(raw).hexdigest()!=expected or manifest["revision"]!=item["revision"]
            or manifest["fixture"]!=item["fixture"] or item.get("publication") is not False):
        raise ValueError("summary does not match the report")
    if item.get("schema") in (2,VERSION):return item
