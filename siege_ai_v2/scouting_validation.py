"""Independent, original-video checks for player attribution and missed actions.

The sampling frame uses source clock readings. It never uses the tracker,
the presence of a predicted event, the score, or an identity confidence.
Only the coordinator file pairs a task with the frozen model output.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import random
import re
import unicodedata

from .scouting_benchmark import evaluate, score, summarize

RUBRIC = "fc27-control-review-v1"
DEFAULTS = dict(hz=6, seconds=18, per_half=5, tolerance_ticks=3, seed="clubs-27-1")
HEX64 = re.compile("[0-9a-f]{64}")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encoded(value).encode("ascii")).hexdigest()


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix+".partial")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


def periods(anchors, size):
    """Require a single break near half time and evidence from both ends."""
    if len(anchors)<6 or any(type(t) is not int or type(clock) is not int
                             or not 0 <= t < size or not 0 <= clock < 120*60
                             for t, clock in anchors):
        return
    if any(b[0] <= a[0] for a,b in zip(anchors, anchors[1:])):
        return
    breaks = [(a[0], b[0]) for a,b in zip(anchors, anchors[1:])
              if b[0]-a[0] >= 120 and 2400 <= a[1] < 3150 and 2640 <= b[1] < 3180]
    if len(breaks) != 1 or anchors[0][1] > 420 or anchors[-1][1] < 90*60:
        return
    a, b = breaks[0]
    return (anchors[0][0], a), (b, anchors[-1][0])


def draw(vod, origin, spans, policy):
    """One uniformly sampled contiguous stretch per equal time stratum."""
    n = policy["per_half"]
    length = policy["hz"]*policy["seconds"]
    for half,(first,last) in enumerate(spans, 1):
        for i in range(n):
            start = first + (last-first)*i//n
            stop = first + (last-first)*(i+1)//n
            # Whole-second offsets make the timestamps usable on the VOD.
            lo,hi = (start+5)//6, (stop-length)//6
            if hi < lo:
                raise ValueError("clock span too short for the requested windows")
            rng = random.Random(digest([policy["seed"], vod, origin, half, i]))
            a = 6*rng.randint(lo,hi)
            yield half, a, a+length


def pinned(folder):
    record = json.loads((folder/"refresh.json").read_bytes())
    key = record["key"]
    if (str(record["fixture"]) != folder.name or not isinstance(key,str)
            or not HEX64.fullmatch(key) or not HEX64.fullmatch(record["revision"])
            or record.get("staging_only")):
        raise ValueError("invalid active report")
    path = folder/"history"/key
    raw = (path/"index.html").read_bytes()
    if (record != json.loads((path/"refresh.json").read_bytes()) or
            sha256(raw).hexdigest() != record["files"]["index.html"]):
        raise ValueError("changed pinned report")
    doc = json.JSONDecoder().raw_decode(raw.decode("utf8").split("const data=",1)[1])[0]
    if (doc["id"] != record["fixture"] or doc["revision"] != record["revision"]
            or doc["fps"] != 6 or not re.fullmatch("[0-9]{1,16}", str(doc["vod"]))
            or type(doc["start"]) not in (int,float) or int(doc["start"]) != doc["start"]
            or doc["start"] < 0 or doc["control"].get("publication") is not False):
        raise ValueError("wrong validation timeline")
    return doc,key


def assemble(doc, report, policy):
    clubs = [doc["match"][k+"_team"] for k in ("home","away")]
    if len(set(clubs)) != 2:
        raise ValueError("ambiguous teams")
    roster = {}
    for p in doc["players"]:
        uid = p["uid"]
        if type(uid) is not int or uid <= 0 or str(uid) in roster:
            raise ValueError("ambiguous participant")
        roster[str(uid)] = dict(side=("home","away")[clubs.index(p["club"])],
                                name=p["username"], position=p["position"])
    if Counter(p["side"] for p in roster.values()) != {"home":11,"away":11}:
        raise ValueError("incomplete lineup")
    spans = periods(doc["control"].get("clock_anchors", ()), len(doc["frames"]))
    if not spans:
        return []
    origin = int(doc["start"])
    vod = str(doc["vod"])
    tasks = []
    for half,a,b in draw(vod, origin, spans, policy):
        task = dict(vod=vod, offset=origin+a//6, duration=(b-a)//6, half=half,
                    clubs=clubs, roster=roster)
        code = digest([RUBRIC, task])[:20]
        tasks.append(dict(code=code, public=task, fixture=doc["id"], start=a, end=b,
                          report=report, revision=doc["revision"]))
    return tasks


def make(root, fixtures, output, guard=lambda:None):
    policy = dict(DEFAULTS)
    tasks, skipped = [], {}
    mids = sorted(fixtures)
    if not mids or len(set(mids)) != len(mids) or any(type(x) is not int or x<=0 for x in mids):
        raise ValueError("select distinct positive fixture IDs")
    for mid in mids:
        guard()
        doc, key = pinned(root/str(mid))
        items = assemble(doc,key,policy)
        if not items:
            skipped[str(mid)] = "unverified period limits or missing final clock"
        tasks.extend(items)
        del doc
    if len({q["code"] for q in tasks}) != len(tasks):
        raise ValueError("duplicate period")
    tasks.sort(key=lambda q: q["code"])
    key = dict(rubric=RUBRIC, policy=policy, items=tasks, skipped=skipped, split="development")
    key["batch"] = digest(key)
    folder = output/key["batch"]
    save(folder/"key.json", encoded(key))
    if tasks:
        render(key,folder/"review.html")
    return folder, len(tasks), skipped


def public(key, sources=None):
    info = dict(batch=key["batch"], rubric=RUBRIC,
                tasks=[dict(code=q["code"], **q["public"]) for q in key["items"]])
    if sources:
        validate_pair(key,*sources)
        info["sources"] = [digest(r) for r in sources]
        info["votes"] = [{k:v for k,v in r["reviews"].items()} for r in sources]
    return info


def render(key, path, sources=None):
    html = Path(__file__).with_name("scouting_validation.html").read_text(encoding="utf-8")
    data = encoded(public(key,sources)).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    save(path, html.replace("__BUNDLE__",data))


def identity(value):
    if not isinstance(value, str):
        raise ValueError("use a reviewer name")
    clean = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    if not 2 <= len(clean) <= 100:
        raise ValueError("invalid reviewer")
    return clean


def validate(key, doc, sources=None):
    if (not key["items"] or key["rubric"] != RUBRIC or key["policy"] != DEFAULTS
            or key["batch"] != digest({k:v for k,v in key.items() if k != "batch"})
            or doc.get("rubric") != RUBRIC or doc.get("batch") != key["batch"]
            or doc.get("sources") != sources or not isinstance(doc.get("reviews"),dict)
            or set(doc["reviews"]) != {q["code"] for q in key["items"]}):
        raise ValueError("wrong batch, policy, source votes or incomplete review")
    name = identity(doc["reviewer"])
    for q in key["items"]:
        row = doc["reviews"][q["code"]]
        roster = q["public"]["roster"]
        length = q["end"]-q["start"]
        if (row.get("full_motion") is not True or row.get("complete") is not True
                or type(row.get("events")) is not list or type(row.get("hidden")) is not list):
            raise ValueError("every period needs a completed original-motion review")
        prev = 0
        for interval in row["hidden"]:
            if (not isinstance(interval,list) or len(interval)!=2 or any(type(t) is not int for t in interval)
                    or not prev<=interval[0]<interval[1]<=length):
                raise ValueError("invalid or overlapping hidden intervals")
            prev = interval[1]
        seen = set()
        for e in row["events"]:
            tick,team,outcome = e["tick"],e["team"],e["outcome"]
            if (type(tick) is not int or tick in seen or not 0<=tick<length
                    or any(a<=tick<b for a,b in row["hidden"]) or team not in ("home","away")
                    or outcome not in ("transfer","change")
                    or e.get("difficulty","ordinary") not in
                    ("ordinary","contest","flight","restart","deflection","cut","other")):
                raise ValueError("invalid, hidden or duplicate reference event")
            seen.add(tick)
            other = "away" if team=="home" else "home"
            for role,side in (("actor",team),("receiver",team if outcome=="transfer" else other)):
                uid = e.get(role)
                if uid is not None and (type(uid) is not int or roster.get(str(uid),{}).get("side")!=side):
                    raise ValueError("player does not belong to this team")
            if e.get("actor") is not None and e["actor"]==e.get("receiver"):
                raise ValueError("the same player cannot receive their own pass")
    return name


def validate_pair(key, first, second):
    names = [validate(key,d) for d in (first,second)]
    if names[0] == names[1]:
        raise ValueError("two different reviewers are required")
    return names


def slices(q, rows):
    """Exclude any interval that one of the reviewers could not observe."""
    start = 0
    for a,b in sorted(x for r in rows for x in r["hidden"]):
        if a>start:
            yield start,a,True
        if b>start:
            yield max(a,start),b,False
            start = b
    if start < q["end"]-q["start"]:
        yield start,q["end"]-q["start"],True


def consensus(key, first, second, ruling):
    names = validate_pair(key,first,second)
    judge = validate(key,ruling,[digest(first),digest(second)])
    if judge in names:
        raise ValueError("adjudication requires a third independent person")
    windows = []
    agreement = defaultdict(Counter)
    tol = key["policy"]["tolerance_ticks"]
    for q in key["items"]:
        rows = [r["reviews"][q["code"]] for r in (first,second,ruling)]
        for a,b,visible in slices(q,rows):
            def events(vote):
                return [dict(e,tick=q["start"]+e["tick"]) for e in vote["events"]
                        if visible and a<=e["tick"]<b]
            if visible:
                agreement[q["fixture"]].update(score(events(rows[0]),events(rows[1]),tol))
            windows.append(dict(fixture=q["fixture"],start=q["start"]+a,end=q["start"]+b,
                                report=q["report"],revision=q["revision"],code=q["code"],
                                reviewers=names,adjudicator=judge,adjudicated=True,full_motion=True,
                                reference="fixture sides",observable=visible,changes=events(rows[2])))
    return dict(windows=windows,scope="exchange",stream="control",tolerance_ticks=tol,
                batch=key["batch"],split="development"), summarize(agreement)


def adjudicate(root,key,first,second,ruling):
    labels, agreement = consensus(key,first,second,ruling)
    results = evaluate(labels,root)
    results.update(batch=key["batch"], reviewer_overlap=agreement,
                   sources=[digest(r) for r in (first,second,ruling)])
    return results


def main():
    from .scouting_audit import DB
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--root",type=Path,default=DB.parent/"scouting-evidence")
    commands=cli.add_subparsers(dest="command",required=True)
    build=commands.add_parser("build")
    build.add_argument("--output",type=Path,required=True)
    build.add_argument("fixtures",type=int,nargs="+")
    for action in ("prepare","score"):
        sub=commands.add_parser(action)
        sub.add_argument("key",type=Path)
        sub.add_argument("votes",nargs=2 if action=="prepare" else 3,type=Path)
        sub.add_argument("--out",type=Path,required=True)
    args=cli.parse_args()
    if args.command=="build":
        print(make(args.root,args.fixtures,args.output))
    else:
        key=json.loads(args.key.read_bytes())
        records=[json.loads(path.read_bytes()) for path in args.votes]
        if args.command=="prepare":
            render(key,args.out,records)
        else:
            result=adjudicate(args.root,key,*records)
            save(args.out,json.dumps(result,indent=2,allow_nan=False))
        print(args.out)


if __name__=="__main__":
    main()
