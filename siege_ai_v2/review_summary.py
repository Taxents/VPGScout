"""Read the active shadow library and project one review per fixture, without credit."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import json,sqlite3,hashlib,sys


def read(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)


def report(folder):
    m=json.loads((folder/"manifest.json").read_bytes())
    payload=(folder/"timeline.json").read_bytes()
    if hashlib.sha256(payload).hexdigest()!=m["revision"]:
        raise ValueError("Stale timeline")
    d=json.loads(payload)
    if d["analysis_eligible"] or d["id"]!=m["fixture"]:
        raise ValueError("Wrong review")
    statuses={}
    db=folder/"review.sqlite"
    if db.exists():
        with closing(read(db)) as c:
            for e,i,state,note in c.execute("SELECT episode,item,state,note FROM reviews WHERE revision=?",(m["revision"],)):
                statuses[e,i]=(state,note)
    live=[f for f in d["frames"] if f["live"]]
    roles={}
    for k,role in d["roles"].items():
        gap=longest=0
        count=Counter()
        for f in d["frames"]:
            if f["cut"] or not f["live"]:
                gap=0
            if not f["live"]:
                continue
            value=next((p[3] for p in f["team"] if p[0]==int(k)),0)
            count[value]+=1
            gap=0 if value else gap+1
            longest=max(gap,longest)
        roles[role]=dict(raw=count[1],estimated=count[2],absent=count[0],longest_gap_s=round(longest/d["fps"],3))
    rows=[]
    for i,e in enumerate(d["episodes"]+d.get("issues",[])):
        for j,(label,t,claim) in enumerate(e["rows"]):
            state,note=statuses.get((i,j),("open",""))
            rows.append(dict(episode=i,row=j,role=label,sample=t,evidence=claim,state=state,note=note,
                        url=f'https://www.twitch.tv/videos/{d["vod"]}?t={max(0,int(d["start"]+t/d["fps"])-3)}s'))
    offset=len(d["episodes"])+len(d.get("issues",[]))
    for (i,j),(state,note) in sorted(statuses.items()):
        if i>=offset:
            gap=d["queue"][i-offset]
            rows.append(dict(episode=i,row=j,role=gap["role"],sample=gap["first" if j==0 else "last"],
                             evidence=gap["category"],state=state,note=note))
    return dict(fixture=d["id"],revision=m["revision"],analysis_eligible=False,roles=roles,
        control=Counter(f["control"] for f in live),reviewed=Counter(r["state"] for r in rows),
        team_control_samples=sum(f["control"] in ("HOME","AWAY") for f in live),
        visible_22_and_ball=sum(len(f["team"])==len(f["other"])==11 and bool(f["ball"]) for f in live),
        raw_22_and_ball=sum(len(f["team"])==len(f["other"])==11 and bool(f["ball"]) and f["ball"][2]==1
             and all(p[3]==1 for p in f["team"]+f["other"]) for f in live),
        player_credits=[],rows=rows)


def project(root):
    with closing(read(root/"review-library.sqlite")) as c:
        paths=c.execute("SELECT id,rev,path FROM active JOIN revisions USING(id,rev) ORDER BY id").fetchall()
    result={}
    for mid,rev,p in paths:
        folder=(root/p).resolve()
        if not folder.is_relative_to(root.resolve()):
            raise ValueError("Invalid revision directory")
        r=report(folder)
        if r["fixture"]!=mid or r["revision"]!=rev:
            raise ValueError("Stale pointer")
        result[mid]=r
    return result


if __name__=="__main__":
    root=Path(sys.argv[1])
    output=root/"review-summary.json"
    tmp=output.with_suffix(".partial")
    tmp.write_text(json.dumps(project(root),indent=2,ensure_ascii=False),encoding="utf-8")
    tmp.replace(output)
    print(output)
