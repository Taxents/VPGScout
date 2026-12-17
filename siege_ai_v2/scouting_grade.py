"""Rolling validation of the *reported grade* signal for a position.

This is not a quality label or an independent video rating. Choose borrowing
strength on earlier dates. The evaluation unit is an appearance, with the
uncertainty calculation clustered by fixture. Team context is evaluated as
a separate forecast so roster strength cannot silently become individual skill.
"""
from collections import Counter,defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path
import argparse
import json
import numpy as np
from .scouting_audit import DB,reader
from .scouting_form import sample


def walk(rows):
    buckets=defaultdict(Counter)
    for day,entries in groupby(rows,lambda r:r["day"]):
        games=[r for r in entries if r.get("evidence")=="observed" or r["values"]]
        for r in games:
            u,role=r["uid"],r["role"]
            stats=buckets[role]
            user=buckets[role,u]
            n=user['n']
            if not n or stats["n"]-n<20:continue
            base=(stats["sum"]-user["sum"])/(stats["n"]-n)
            def context(group):
                value=buckets[role,group,r[group]]
                played=buckets[role,group,r[group],u]
                return (value["sum"]-played["sum"]-base*(value["n"]-played["n"]))/(value["n"]-played["n"]+20)
            # Same-role history. Exclude every observation of this participant
            # from their role, club and opponent baselines.
            yield dict(day=day,role=role,fixture=r["match_id"],uid=u,
                y=r["match_rating"],n=n,total=user["sum"],base=base,
                team=context("club"),opponent=context("opponent"))
        for r in games:
            role,u=r["role"],r["uid"]
            keys=[role,(role,u)]
            for group in ("club","opponent"):
                keys.extend([(role,group,r[group]),(role,group,r[group],u)])
            for key in keys:
                buckets[key]["n"]+=1
                buckets[key]["sum"]+=r["match_rating"]


def evaluate(rows,split="2026-12-08"):
    records=list(walk(rows))
    dev=[r for r in records if r["day"]<split]
    held=[r for r in records if r["day"]>=split]
    if not held or not dev:raise ValueError("two time windows are required")
    def score(data,size,team=0,opp=0):
        result=[]
        for r in data:
            residual=(r["total"]-r["base"]*r["n"])/(size+r["n"])
            forecast=r["base"]+residual+team*r["team"]+opp*r["opponent"]
            result.append(forecast-r["y"])
        return np.array(result)
    sizes=(0,1,2,3,4,6,8,10,12,16,24,32,64,128)
    errors={size:round(float(np.mean(score(dev,size)**2)),6) for size in sizes}
    best=min(errors,key=errors.get)
    forecast=min((float(np.mean(score(dev,size,a,b)**2)),size,a,b)
                 for size in sizes for a in (0,.25,.5,.75,1,1.5) for b in (0,.25,.5,.75,1))
    by_kind={"role":np.array([r["base"]-r["y"] for r in held]),
             "unpooled":score(held,0),"shrunk":score(held,best),
             "with_team_and_opponent":score(held,*forecast[1:])}
    def describe(delta):
        return dict(mae=round(float(np.mean(abs(delta))),5),rmse=round(float(np.sqrt(np.mean(delta**2))),5))
    ids,inverse=np.unique([r["fixture"] for r in held],return_inverse=True)
    draws=np.random.default_rng(998).integers(len(ids),size=(4000,len(ids)))
    def gap(a,b):
        values=np.bincount(inverse,weights=by_kind[a]**2-by_kind[b]**2)
        n=np.bincount(inverse)
        return np.percentile(values[draws].sum(1)/n[draws].sum(1),[2.5,97.5]).round(6).tolist()
    roles={}
    for role in sorted({r["role"] for r in held}):
        rows=np.array([r["role"]==role for r in held])
        roles[role]=dict(n=int(rows.sum()),**{kind:describe(d[rows]) for kind,d in by_kind.items()})
    return dict(target="next reported VPG grade in the same position",split=split,
          training=len(dev),held=len(held),fixtures=len(ids),users=len({r['uid'] for r in held}),
          prior=best,context_setting=list(forecast[1:]),development_mse=errors,
          results={k:describe(err) for k,err in by_kind.items()},
          mse_intervals=dict(shrunk_vs_role=gap("shrunk","role"),
            shrunk_vs_unpooled=gap("shrunk","unpooled"),
            adjusted_vs_shrunk=gap("with_team_and_opponent","shrunk")),
          by_role=roles,publication=False)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--db",type=Path,default=DB)
    p.add_argument("--out",type=Path)
    p.add_argument("--split",default="2026-12-08")
    args=p.parse_args()
    with closing(reader(args.db)) as db:result=evaluate(sample(db),args.split)
    if args.out:args.out.write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    print({k:v for k,v in result.items() if k not in ("by_role","development_mse")})
