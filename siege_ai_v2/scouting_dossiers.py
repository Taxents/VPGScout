"""Prospective VPG scouting snapshots. Legacy records become available at capture."""
import argparse
from collections import Counter,defaultdict
from contextlib import closing
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import zlib

from .scouting_audit import DB,reader
from .scouting_form import LABELS,sample
from .scouting_refresh import fresh
from .scouting_summary import load as load_summary

MODEL="last-8-formations-v1"


def instant(value):
    dt=datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("UTC offset required")
    return dt.astimezone(timezone.utc).isoformat()


def forecast(history):
    recent=[(mid,form) for mid,form in history if form][:8]
    counts=Counter(form for _,form in recent)
    if len(recent)<3:
        return None
    form,n=counts.most_common(1)[0]
    if 2*n<=len(recent):
        return None
    return dict(shape=form,hits=n,n=len(recent),ids=[m for m,_ in recent])


def collect(db,seen,links,reports=None):
    reports=reports or {}
    history=defaultdict(list)
    fixtures={}
    upcoming=[]
    for r in db.execute("""SELECT * FROM fixtures WHERE is_forfeit=0 AND
          status IN ('complete','scheduled') AND julianday(kickoff_utc) IS NOT NULL
          ORDER BY julianday(kickoff_utc) DESC, match_id DESC"""):
        try:
            date=instant(r["kickoff_utc"])
        except ValueError:
            continue
        mid=r["match_id"]
        clubs=[r[s+"_slug"] for s in ("home","away")]
        if not all(clubs) or clubs[0]==clubs[1] or r["home_team"]==r["away_team"]:
            continue
        f=dict(id=mid,date=date,clubs=clubs,names=[r["home_team"],r["away_team"]])
        if r["status"]=="scheduled" and date>seen:
            upcoming.append(f)
        elif r["status"]=="complete" and date<seen:
            f["forms"]=[r[s+"_formation"] or "" for s in ("home","away")]
            f["score"]=[r["home_score"],r["away_score"]]
            f["league"]=r["league_slug"]
            f["season"]=r["season"] if "season" in r.keys() else ""
            if mid in links:
                f["report"]=links[mid]
            fixtures[mid]=f
            for club,shape in zip(clubs,f["forms"]):
                history[club].append((mid,shape))
    for f in upcoming:
        f["predictions"]=[forecast(history[slug]) for slug in f["clubs"]]
    players=[]
    appearances=[]
    excluded=Counter()
    accounts=defaultdict(dict)
    for p in sample(db):
        f=fixtures.get(p["match_id"])
        if (not f or p.get("lineup_linked")==0 or p["identities"]!=1 or p["team_slug"] not in f["clubs"]
                or not p["username"]):
            excluded["unmatched lineup"]+=1
            continue
        side=f["clubs"].index(p["team_slug"])
        if f["names"][side]!=p["club"]:
            excluded["unmatched lineup"]+=1
            continue
        status="grade only" if p.get("grade_only") else p["evidence"]
        stats=[p["values"].get(k) for k in LABELS] if p["values"] else None
        if status!="observed":excluded[status]+=1
        players.append([p["uid"],p["username"],p["match_id"],side,p["role"],stats,status])
        appearances.append((p,side))
        accounts[p["match_id"]][p["uid"]]=(side,p["position"],p["username"])
    videos={}
    for mid,summary in reports.items():
        if mid not in fixtures or mid not in links:continue
        f=fixtures[mid]
        # A later roster correction must invalidate the name-to-video join.
        if (summary["date"]!=f["date"][:10] or f["names"]!=[a["name"] for a in summary["clubs"]]
                or f["score"]!=summary["score"] or summary.get("publication") is not False
                or accounts[mid]!={int(u):(p["side"],p.get("role"),(p.get("name") or "").strip())
                                   for u,p in summary["players"].items()}):
            f.pop("report",None)
            excluded["stale report"]+=1
            continue
        videos[mid]=summary
    from .scouting_roles import build as role_evidence
    roles=role_evidence(db,fixtures,appearances,seen)
    from .scouting_observations import build as project,year
    active=max((year(f.get("season")) or 0 for f in fixtures.values()),default=0)
    observations=project(fixtures,videos,active)
    return dict(model=MODEL,sample="fixture-role-v3",fields=LABELS,fixtures=fixtures,roles=roles,
                upcoming=upcoming[::-1],players=players,videos=videos,observations=observations,withheld=dict(excluded))


def audit(previous,current):
    for f in previous["upcoming"]:
        observed=current["fixtures"].get(str(f["id"]))
        if not observed or any(f[k]!=observed[k] for k in ("clubs","date")):
            continue
        for i,p in enumerate(f["predictions"]):
            if p and observed["forms"][i]:
                actual=observed["forms"][i]
                yield dict(id=f["id"],club=f["names"][i],predicted=p["shape"],
                           actual=actual,correct=p["shape"]==actual)


def freeze(c,data,seen):
    c.execute("""CREATE TABLE IF NOT EXISTS snapshots(
        observed TEXT PRIMARY KEY, checksum TEXT NOT NULL, payload BLOB NOT NULL)""")
    raw=json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    key=sha256(raw).hexdigest()
    last=c.execute("SELECT observed,checksum FROM snapshots ORDER BY observed DESC LIMIT 1").fetchone()
    if last and seen<last[0]:
        raise ValueError("clock moved backwards")
    if not last or last[1]!=key:
        c.execute("INSERT INTO snapshots VALUES(?,?,?)",(seen,key,zlib.compress(raw)))
    return key


def restore(c,cutoff):
    row=c.execute("""SELECT * FROM snapshots WHERE observed<=?
                     ORDER BY observed DESC LIMIT 1""",(instant(cutoff),)).fetchone()
    if not row:
        raise ValueError("no snapshot available by that cutoff")
    raw=zlib.decompress(row[2])
    if sha256(raw).hexdigest()!=row[1]:
        raise ValueError("damaged scouting snapshot")
    return dict(observed=row[0],checksum=row[1],**json.loads(raw))


def score_links(summary, doc):
    """Offer the source when a verified score has no reliable finish time.

    A time belongs to the scoreboard observation. Only a separate, bound
    finish gives a replay jump. There is deliberately no field for a player.
    """
    from .scouting_context import scoreboard
    cues = doc.get("scoreboard") or []
    score = summary["score"]
    if (doc["id"] != summary["fixture"] or doc["revision"] != summary["revision"]
            or str(doc["vod"]) != str(summary["vod"]) or doc["start"] != summary["start"]
            or not str(doc["vod"]).isascii() or not str(doc["vod"]).isdecimal()
            or summary["fps"] != 6 or summary["start"] < 0
            or len(cues) != sum(score)
            or any(type(c["i"]) is not int or not 0 <= c["i"] < len(doc["frames"]) for c in cues)
            or scoreboard(cues, score, len(doc["frames"])) != score):
        return None
    indexed = {}
    for i, e in enumerate(doc["tactics"]["moments"]):
        if e["kind"] != "finish":
            continue
        if (e["id"] != i or e.get("person") or not 0 <= e["at"] <= e["read"]
                or e["read"] in indexed):
            return None
        indexed[e["read"]] = e
    result = []
    last = [0, 0]
    for cue in cues:
        value = [int(x) for x in cue["display"].split("-")]
        side = 0 if value[0] > last[0] else 1
        finish = indexed.pop(cue["i"], None)
        if finish and finish["scoring"] != side:
            return None
        result.append(dict(score=value, read=cue["i"], moment=finish["id"] if finish else None))
        last = value
    return None if indexed else result


def scoring_from_report(folder, summary):
    try:
        page = (folder/"index.html").read_text(encoding="utf-8")
        doc = json.JSONDecoder().raw_decode(page.split("const data=",1)[1])[0]
        return score_links(summary, doc)
    except (OSError, KeyError, TypeError, IndexError, ValueError, AttributeError):
        return None


def build(database,cutoff=None):
    historical=cutoff is not None
    root=database.parent/"scouting-dossiers"
    root.mkdir(exist_ok=True)
    with closing(sqlite3.connect(root/"history.sqlite",timeout=0)) as c:
        c.execute("BEGIN IMMEDIATE")
        if cutoff is None:
            links={}
            reports={}
            score_cards={}
            for path in sorted((database.parent/"scouting-evidence").glob("*/refresh.json")):
                try:
                    record=json.loads(path.read_bytes())
                    key=record["key"]
                    if (str(record["fixture"])!=path.parent.name or len(key)!=64 or
                            any(k not in "0123456789abcdef" for k in key)):continue
                    saved=path.parent/"history"/key
                    if not fresh(saved,key) or json.loads((saved/"refresh.json").read_bytes())!=record:
                        continue
                    report=load_summary(saved,record)
                    if report:
                        reports[record["fixture"]]=report
                        score_cards[record["fixture"]]=scoring_from_report(saved,report)
                    links[record["fixture"]]=key
                except (KeyError,ValueError,TypeError,OSError):
                    # A bad analysis cannot suppress otherwise valid fixture records.
                    continue
            with closing(reader(database)) as src:
                src.execute("BEGIN")
                src.execute("SELECT count(*) FROM fixtures").fetchone()
                cutoff=datetime.now(timezone.utc).isoformat()
                captured=collect(src,cutoff,links,reports)
                for mid in captured["videos"]:
                    if score_cards.get(mid) is not None:
                        captured["fixtures"][mid]["scoreChanges"]=score_cards[mid]
                freeze(c,captured,cutoff)
        data=restore(c,cutoff)
        # Compare each target against its first recorded forecast once.
        used=set()
        data["audit"]=[]
        for (t,) in c.execute("SELECT observed FROM snapshots WHERE observed<? ORDER BY observed",(data["observed"],)):
            past=restore(c,t)
            for row in audit(past,data):
                token=(row["id"],row["club"],past["model"])
                if token not in used:
                    used.add(token)
                    data["audit"].append(dict(row,asof=t,model=past["model"]))
        template=Path(__file__).with_suffix(".html").read_text(encoding="utf8")
        for token,name in (("STYLE","scouting_directory.css"),("SCRIPT","scouting_directory.js")):
            asset=Path(__file__).with_name(name).read_text(encoding="utf8")
            if token=="SCRIPT":
                player=Path(__file__).with_name("scouting_player.js").read_text(encoding="utf8")
                asset=asset.replace("// __PLAYER_LIBRARY__",player)
            template=template.replace("__"+token+"__",asset)
        page=template.replace("__DATA__",json.dumps(data,allow_nan=False,separators=(",",":")).replace("<","\\u003c"))
        dest=root/("index.html" if not historical else data["checksum"]+".html")
        tmp=dest.with_suffix(".partial")
        tmp.write_text(page,encoding="utf8")
        c.commit()
        if not historical:
            from .scouting_observations import save
            save(root,data["observations"])
        tmp.replace(dest)
        return dest


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--as-of")
    args=parser.parse_args()
    print(build(args.db,args.as_of))
