"""Blinded movement judgements for development. Keep the fixture key outside the task."""
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path
import json
import math
import random
from .scouting_actions import boundary,position,xy,DIRECT,SIDES
from .scouting_space import direction
from .scouting_audit import DB
from .scouting_refresh import fresh
from .scouting_opportunities import rows,supported

class NoWindows(ValueError):
    """Source report is valid but has no comparable opportunities."""


def digest(obj):
    return sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def prepare(data,row):
    frames=data["frames"]
    start=row["start"]
    if start<12 or row["end"]!=start+13 or not row["observed"]:
        return
    chunk=frames[start-12:start+13]
    side=row["slot"]//11
    sign=direction(chunk[12],side)
    if not sign or len(chunk)!=25 or any(boundary(f) or f.get("supplemental_pose") or f.get("cut") or direction(f,side)!=sign
                                      or not f.get("ball") or f["ball"][2]==7 for f in chunk):
        return
    if any(t in data["aftermath"] for t in range(start-12,start+13)):
        return
    def point(p,src):
        x,y=p
        if sign==-1:
            x,y=105-x,68-y
        return [round(x,2),round(y,2),int(src in DIRECT)]
    # Rotate both axes. Subject first, possible carrier second, team then opponents.
    if not supported(chunk,row):
        return
    order=[]
    for team in (side,1-side):
        order.extend(k for k in (row["slot"],row["carrier"]) if k//11==team)
        order.extend(k for k in range(team*11,team*11+11) if k not in order)
    if len(set(order))!=22:
        raise ValueError("ambiguous participant")
    for f in chunk:
        if any(k!=order[0] and math.dist(position(f,k),position(f,order[0]))<1.8 for k in order[:11]):
            return
    samples=[[point(position(f,k),f[SIDES[k//11]][k%11][3]) for k in order]+
             [point(xy(f["ball"]),f["ball"][2])] for f in chunk]
    key=dict(fixture=data["id"],revision=data["revision"],start=start,slot=row["slot"],kind=row["kind"])
    return dict(code=digest(key)[:20],kind=row["kind"],samples=samples),key


def build(root,output,limit=8,fixtures=None):
    pool=defaultdict(list)
    exclusions={}
    for folder in sorted(root.iterdir()):
        if not folder.name.isdigit() or not (folder/"refresh.json").exists():
            continue
        if fixtures is not None and int(folder.name) not in fixtures:
            continue
        record=json.loads((folder/"refresh.json").read_bytes())
        if not fresh(folder,record["key"]):
            raise ValueError("stale report")
        page=(folder/"index.html").read_text(encoding="utf8")
        data=json.JSONDecoder().raw_decode(page.split("const data=",1)[1])[0]
        if data["id"]!=int(folder.name) or data["revision"]!=record["revision"]:
            raise ValueError("wrong fixture")
        rejected=Counter()
        for r in [*data["actions"]["movement"],*rows(data,rejected)]:
            item=prepare(data,r)
            if item:
                pool[data["id"],r["kind"]].append(item)
            else:
                rejected[r["kind"]+" · incomplete or ambiguous tracking"]+=1
        exclusions[data["id"]]=dict(rejected)
    rng=random.Random(27)
    used=defaultdict(list)
    chosen=[]
    for group in sorted(pool,key=lambda k:len(pool[k])):
        candidates=pool[group]
        rng.shuffle(candidates)
        selected=0
        for item,key in candidates:
            if any(abs(t-key["start"])<30 for t in used[key["fixture"]]):
                continue
            used[key["fixture"]].append(key["start"])
            chosen.append((item,key))
            selected+=1
            if selected==limit:
                break
    if not chosen:
        raise NoWindows("no eligible windows")
    rng.shuffle(chosen)
    tasks=[item for item,_ in chosen]
    batch=digest(dict(tasks=tasks,rubric=2))
    bundle=dict(batch=batch,rubric=2,tasks=tasks)
    key=dict(batch=batch,rubric=2,items={item["code"]:k for item,k in chosen},excluded=exclusions)
    target=output/batch
    target.mkdir(exist_ok=True,parents=True)
    view=Path(__file__).with_name("scouting_blind.html").read_text(encoding="utf8")
    for file,content in [("key.json",json.dumps(key,sort_keys=True)),("index.html",view.replace("__TASKS__",json.dumps(bundle)))]:
        temp=target/(file+".partial")
        temp.write_text(content,encoding="utf8")
        temp.replace(target/file)
    return target,Counter(t["kind"] for t in tasks)


def agreement(key,records):
    """Report differences, never convert anonymous scores into named match grades."""
    votes=defaultdict(list)
    seen=set()
    for doc in records:
        name=doc["reviewer"].strip().casefold()
        if not name or name in seen or doc["batch"]!=key["batch"] or doc["rubric"]!=key["rubric"]:
            raise ValueError("duplicate or incompatible review")
        seen.add(name)
        for code,r in doc["votes"].items():
            if code not in key["items"] or r["before"] not in ("yes","no","unknown"):
                raise ValueError("invalid task")
            if r.get("after") is None:
                continue
            if r["after"] not in ("effective","limited","missed","unknown"):
                raise ValueError("invalid judgement")
            if r["before"]!="yes" and r["after"]!="unknown":
                raise ValueError("cannot score unobservable opportunity")
            votes[code].append((r["before"],r["after"]))
    report=Counter()
    for code in key["items"]:
        group=votes[code]
        if len(group)<2:
            report["insufficient"]+=1
        elif len(set(group))>1:
            report["disputed"]+=1
        elif group[0][0]!="yes" or group[0][1]=="unknown":
            report["untested"]+=1
        else:
            report["consistent"]+=1
    return dict(reviewers=len(seen),counts=dict(report),publication=False)


if __name__=="__main__":
    import sys
    if sys.argv[1:]:
        key,*reviews=(json.loads(Path(p).read_bytes()) for p in sys.argv[1:])
        print(json.dumps(agreement(key,reviews)))
    else:
        print(build(DB.parent/"scouting-evidence",DB.parent/"scouting-blind"))
