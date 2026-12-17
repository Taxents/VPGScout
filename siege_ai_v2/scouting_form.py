"""Descriptive role and usage profiles backed by individual VPG fixtures.

The target is the next recorded count in the same position, never a game
rating. Missing, disputed and undated records do not become zeros. A nominal
position in the VPG record remains distinct from an in-game role.
"""
from collections import Counter,defaultdict
from contextlib import closing
from itertools import groupby
from math import log,sqrt
from pathlib import Path
import argparse
import json
import sqlite3

from .scouting_audit import DB,reader


FIELDS=("passes_made","tackles_made","shots","goals","assists","saves")
LABELS=("passes","tackles","shots","goals","assists","saves")
from siege_engine.vpg.taxonomy import GROUP, ROLES
# Broad exceedance checks for corrupted counters, never winsorize the source.
LIMITS=(125,50,45,24,24,50)
SQL=Path(__file__).with_name("scouting_sample.sql").read_text(encoding="utf8")
VERSION="role-counts-2"


def sample(connection):
    connection.row_factory=sqlite3.Row
    result=[]
    for row in connection.execute(SQL):
        item=dict(row)
        role=GROUP.get(row["position"],row["position"])
        item.update(role=role,day=row["played"][:10],opponent=row["away_team"]
                    if row["club"]==row["home_team"] else row["home_team"])
        if role not in ROLES and item["evidence"]=="observed":item["evidence"]="invalid"
        values={}
        # A player can have a grade but lack every individual counter.
        # Retain the grade and ordinary zeros in a populated report. Withhold
        # an entirely blank line from action rates, including peer baselines.
        if item["evidence"]=="observed":
            for k,field in enumerate(FIELDS):
                value=row[field]
                if (field=="saves" and role!="GK") or (role=="GK" and k in (1,2,3,4)):continue
                if type(value) in (float,int) and 0<=value<=LIMITS[k] and int(value)==value:
                    values[LABELS[k]]=int(value)
        item["grade_only"]=item["evidence"]=="observed" and not any(values.values())
        if item["grade_only"]:values.clear()
        item["values"]=values
        result.append(item)
    return result


def reporting(rows):
    counts=Counter(r["evidence"] for r in rows)
    per_game=defaultdict(Counter)
    for r in rows:per_game[r["match_id"]][r["evidence"]]+=1
    return dict(records=len(rows),reasons=dict(counts),fixtures=len(per_game),
                grade_only=sum(r.get("grade_only",False) for r in rows),
                conflict={mid:k for mid,c in per_game.items() for k in c if "conflict" in k},
                observed_users=len({r["uid"] for r in rows if r["values"]}))


class History:
    def __init__(self):
        # Pair [total, n] by account and actual listed position.
        self.roles=defaultdict(Counter)
        self.people=defaultdict(Counter)
        self.clubs=defaultdict(Counter)
        self.opponents=defaultdict(Counter)

    def update(self,rows):
        for r in rows:
            if not r["values"]:continue
            for field,value in r["values"].items():
                key=r["role"],field
                for c in (self.roles[key],self.people[r["uid"],*key],
                          self.clubs[r["club"],*key],self.opponents[r["opponent"],*key]):
                    c["n"]+=1
                    c["total"]+=value

    def before(self,row,field):
        key=row["role"],field
        role=self.roles[key]
        p=self.people[row["uid"],*key]
        club=self.clubs[row["club"],*key]
        opp=self.opponents[row["opponent"],*key]
        if role["n"]<25:return
        # The comparison group excludes the player's own observations.
        group=role["n"]-p["n"]
        if group<20:return
        base=(role["total"]-p["total"]+.5)/(group+1)
        def adjusted(q):return (q["total"]+20*base)/(q["n"]+20)
        return p["n"],p["total"],base,sqrt(adjusted(club)*adjusted(opp))


def examples(rows):
    """Update after a whole date to keep same-night fixtures out of training."""
    history=History()
    for day,group in groupby(rows,lambda r:r["day"]):
        games=list(group)
        for row in games:
            for field,y in row["values"].items():
                context=history.before(row,field)
                if context and context[0]:
                    yield day,row["match_id"],row["uid"],field,y,*context
        history.update(games)


def loss(y,estimate):
    # Poisson negative log likelihood up to a constant shared by all models.
    return estimate-y*log(max(.001,estimate))


def evaluate(rows,split="2026-12-08"):
    """Train regularization on prior dates, then roll the fixed model forward."""
    from statistics import mean
    records=list(examples(rows))
    trained=[r for r in records if r[0]<split]
    held=[r for r in records if r[0]>=split]
    stats={}
    for field in LABELS:
        settings=[(size,club) for size in (1,2,4,8,16,32,64,256) for club in (0.,.5,1.)]
        training=[r for r in trained if r[3]==field]
        check=[r for r in held if r[3]==field]
        if not training or not check:continue
        def estimate(row,setting):
            _,_,_,_,y,n,total,base,adjusted=row
            size,club=setting
            return (total+size*(base+club*(adjusted-base)))/(n+size)
        best=min(settings,key=lambda p:sum(loss(r[4],estimate(r,p)) for r in training))
        totals=defaultdict(list)
        games=defaultdict(lambda:defaultdict(list))
        for r in check:
            day,mid,uid,f,y,n,total,base,adjusted=r
            for kind,pred in (("role",base),("raw",total/n),("model",estimate(r,best))):
                err=loss(y,pred)
                totals[kind].append((abs(y-pred),err,(y-pred)**2))
                games[mid][kind].append(err)
        def score(kind):
            absolute,logloss,mse=zip(*totals[kind])
            return dict(mae=round(mean(absolute),4),nll=round(mean(logloss),4),rmse=round(sqrt(mean(mse)),4))
        # Cluster uncertainty by fixture. Within-match player rows move together.
        import numpy as np
        sample=np.array([[sum(r["model"])-sum(r["role"]),len(r["role"])] for r in games.values()])
        boot=np.random.default_rng(14012).integers(len(sample),size=(1200,len(sample)))
        sums=sample[boot].sum(1)
        interval=np.percentile(sums[:,0]/sums[:,1],[2.5,97.5]).round(5).tolist()
        stats[field]=dict(training=len(training),held=len(check),games=len(games),users=len({r[2] for r in check}),
              prior=best[0],club_share=best[1],role=score("role"),raw=score("raw"),model=score("model"),
              fixture_interval=interval)
    return dict(version=VERSION,split=split,first=rows[0]["day"] if rows else None,last=rows[-1]["day"] if rows else None,
                statistics=stats,quality=reporting(rows))


def export(db,out):
    with closing(reader(db)) as c:rows=sample(c)
    result=evaluate(rows)
    out.write_text(json.dumps(result,indent=2,sort_keys=True),encoding="utf8")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--out",type=Path,required=True)
    arg=parser.parse_args()
    print(json.dumps(export(arg.db,arg.out),indent=2))
