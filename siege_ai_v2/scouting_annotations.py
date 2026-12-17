"""Validate and replay a local scout's review without writing published statistics."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
from .scouting_audit import DB, reader
from .scouting_review import open_review, register, decide, undo, loss_summary, outcome, reviewed_rate
from .scout_evidence import goal_aftermath, roster


def replay(c,database,source,record):
    raw=(source/"timeline.json").read_bytes()
    d=json.loads(raw)
    revision=hashlib.sha256(raw).hexdigest()
    manifest=json.loads((source/"manifest.json").read_bytes())
    if (revision!=record["revision"] or revision!=manifest["revision"] or d["id"]!=record["fixture"]
            or d["id"]!=manifest["fixture"] or not d.get("persistent_slots") or d["fps"]!=6
            or len(d["frames"])!=manifest["frames"]):
        raise ValueError("review does not match the source")
    with closing(reader(database)) as db:
        players=roster(db,d["id"])
        home,away=db.execute("SELECT home_team,away_team FROM fixtures WHERE match_id=?",(d["id"],)).fetchone()
    mint=record["mint"]
    if mint not in (home,away) or home==away or not record["mapping_evidence"].strip():
        raise ValueError("missing side evidence")
    teams=(mint,away if home==mint else home)
    sides={n:[p["uid"] for p in players if p["club"]==club] for n,club in enumerate(teams)}
    if any(len(side)!=11 for side in sides.values()):
        raise ValueError("incomplete or ambiguous lineup")
    register(c,revision,d["id"],d["frames"],sides,goal_aftermath(d["frames"]))
    ids=[]
    for step in record["steps"]:
        parent=step.get("previous")
        if parent is not None and (type(parent)!=int or not 0<=parent<len(ids)):
            raise ValueError("missing previous decision")
        if step["action"]=="undo" and parent is not None:
            decision=undo(c,ids[parent],step["author"],step["reason"])
        elif step["action"]=="assign":
            decision=decide(c,revision,step["slot"],step["start"],step["end"],step["uid"],
                step["author"],step["reason"],ids[parent] if parent is not None else None)
        else:
            raise ValueError("unknown review action")
        ids.append(decision)
    verdicts=[]
    for step in record.get("outcomes",[]):
        prev=step.get("previous")
        if prev is not None and (type(prev)!=int or not 0<=prev<len(verdicts)):
            raise ValueError("missing prior outcome")
        verdicts.append(outcome(c,revision,step["start"],step["verdict"],step["author"],step["reason"],
                                verdicts[prev] if prev is not None else None))
    return {p["uid"]:dict(loss_summary(c,revision,p["uid"]),
            reviewed=reviewed_rate(c,revision,p["uid"])) for p in players}


def publish_review(database,source,record,target):
    # A new isolated ledger per review. A failed import never replaces an accepted one.
    import os,tempfile
    target=Path(target)
    target.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged=Path(tmp)/"review.sqlite"
        with closing(open_review(staged)) as c:
            summary=replay(c,database,source,record)
            c.execute("CREATE TABLE review_input(payload TEXT NOT NULL)")
            c.execute("INSERT INTO review_input VALUES(?)",(json.dumps(record,sort_keys=True),))
        if os.name=="nt":
            # Windows rename is atomic within this directory and refuses existing files.
            staged.rename(target)
        else:
            os.link(staged,target)
    return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("record",type=Path)
    parser.add_argument("target",type=Path)
    parser.add_argument("--db",type=Path,default=DB)
    args=parser.parse_args()
    print(json.dumps(publish_review(args.db,args.source,json.loads(args.record.read_bytes()),args.target)))
