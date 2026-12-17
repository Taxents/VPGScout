"""Link blinded movement judgements to independently reviewed identity intervals."""
import argparse
from collections import Counter,defaultdict
from contextlib import closing
from pathlib import Path
import json
from .scouting_blind import agreement,digest
from .scouting_audit import reader


def checked_key(folder):
    key=json.loads((folder/"key.json").read_bytes())
    text=(folder/"index.html").read_text(encoding="utf8")
    bundle=json.JSONDecoder().raw_decode(text.split("const data=",1)[1])[0]
    computed=digest(dict(tasks=bundle["tasks"],rubric=bundle["rubric"]))
    if (computed!=key["batch"] or computed!=bundle["batch"] or key["rubric"]!=bundle["rubric"]
            or len(key["items"])!=len(bundle["tasks"])):
        raise ValueError("assessment package changed")
    for item in bundle["tasks"]:
        meta=key["items"][item["code"]]
        if digest(meta)[:20]!=item["code"] or item["kind"]!=meta["kind"]:
            raise ValueError("assessment key changed")
    return key


def observe(key,reviews,ledgers):
    summary=agreement(key,reviews)
    sources={}
    for c in ledgers:
        for rev,mid in c.execute("SELECT revision,fixture FROM review_sources"):
            if mid in sources:
                raise ValueError("select one reviewed revision per fixture")
            sources[mid]=(rev,c)
    cases=[]
    reasons=Counter()
    for code,meta in key["items"].items():
        votes=[(doc["reviewer"].strip().casefold(),doc["votes"][code]) for doc in reviews
               if code in doc["votes"] and doc["votes"][code].get("after")]
        if len(votes)<2:
            reasons["insufficient"]+=1
            continue
        if len({(v["before"],v["after"]) for _,v in votes})!=1:
            reasons["disputed"]+=1
            continue
        decision=votes[0][1]
        if decision["before"]!="yes" or decision["after"]=="unknown":
            reasons["untested"]+=1
            continue
        rev,c=sources.get(meta["fixture"],(None,None))
        if rev!=meta["revision"]:
            reasons["missing matching identity ledger"]+=1
            continue
        t=meta["start"]
        matches=c.execute("""SELECT id,uid,author FROM current_decisions
            WHERE revision=? AND slot=? AND start<=? AND end>=? AND uid IS NOT NULL""",
            (rev,meta["slot"],t-12,t+13)).fetchall()
        if len(matches)!=1:
            reasons["identity does not cover the full window"]+=1
            continue
        identity,uid,author=matches[0]
        if author.strip().casefold() in {name for name,_ in votes}:
            reasons["identity reviewer also scored the case"]+=1
            continue
        cases.append(dict(meta,code=code,uid=uid,identity_decision=identity,response=decision["after"]))
    return dict(batch=key["batch"],agreement=summary,excluded=dict(reasons),cases=cases,publication=False)


def components(cases):
    groups=defaultdict(list)
    for row in cases:
        groups[row["uid"],row["kind"]].append(row)
    result=[]
    for (uid,kind),rows in sorted(groups.items()):
        fixtures=defaultdict(list)
        for row in rows:
            fixtures[row["fixture"]].append(row["response"]=="effective")
        # Give each match equal weight. One long passage must not define a profile.
        rates=[sum(v)/len(v) for v in fixtures.values()]
        result.append(dict(uid=uid,kind=kind,fixtures=len(fixtures),eligible=len(rows),
            counts=dict(Counter(r["response"] for r in rows)),
            match_balanced_fraction=sum(rates)/len(rates) if len(rates)>1 else None,
            codes=[r["code"] for r in rows],grade=None))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--reviews",nargs="+",type=Path,required=True)
    parser.add_argument("--ledgers",nargs="*",type=Path,default=[])
    args=parser.parse_args()
    from contextlib import ExitStack
    with ExitStack() as stack:
        connections=[stack.enter_context(closing(reader(path))) for path in args.ledgers]
        for c in connections:
            c.execute("BEGIN")
        result=observe(checked_key(args.folder),[json.loads(p.read_bytes()) for p in args.reviews],connections)
        print(json.dumps(dict(result,components=components(result["cases"])),indent=2))
