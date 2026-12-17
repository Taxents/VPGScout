"""Shadow calibration against independent blinded scouts. Never writes player grades."""
from collections import defaultdict
import numpy as np
from scipy.stats import beta


def rate(positive, eligible, a, b):
    if not (0<=positive<=eligible and a>0 and b>0):
        raise ValueError("invalid counts or prior")
    if not eligible:
        return None
    alpha,omega=a+positive,b+eligible-positive
    return dict(mean=alpha/(alpha+omega),interval=beta.ppf([.025,.975],alpha,omega).tolist())


def evaluate(train, holdout, features, seed=27):
    """One role and one component at a time. Block all shared clubs and sources."""
    if not train or not holdout:
        return dict(status="withheld",reason="missing independent labels")
    if not features or len(set(features))!=len(features):
        raise ValueError("features must be unique")
    rows=train+holdout
    if len({r["role"] for r in rows})!=1 or len({r["component"] for r in rows})!=1:
        raise ValueError("mixed cohorts")
    if len({(r["fixture"],r["uid"]) for r in rows})!=len(rows):
        raise ValueError("duplicate participant match")
    for key in ("fixture","source"):
        if {r[key] for r in train} & {r[key] for r in holdout}:
            raise ValueError("holdout leakage")
    if {c for r in train for c in r["clubs"]} & {c for r in holdout for c in r["clubs"]}:
        raise ValueError("holdout clubs overlap")
    for r in rows:
        if (len(r["clubs"])!=2 or len(set(r["clubs"]))!=2 or r["blinded"] is not True
                or len({s.strip().casefold() for s in r["scouts"] if s.strip()})!=len(r["scouts"])
                or len(r["scouts"])<2 or r["identity_verified"] is not True or r["eligible"]<=0
                or r["available_at"]<r["kickoff"]):
            return dict(status="withheld",reason="insufficient evidence")
    if max(r["available_at"] for r in train)>=min(r["kickoff"] for r in holdout):
        raise ValueError("future training data")
    x=np.array([[r["features"][k] for k in features] for r in rows],dtype=float)
    y=np.array([np.mean(list(r["scouts"].values())) for r in rows])
    raw=np.array([r["raw_baseline"] for r in rows],dtype=float)
    if not all(np.isfinite(v).all() for v in (x,y,raw)):
        raise ValueError("missing feature or label")
    n=len(train)
    x=(x-x[:n].mean(axis=0))/np.maximum(x[:n].std(axis=0),1e-8)
    mean=y[:n].mean()
    coef=np.linalg.solve(x[:n].T@x[:n]+np.eye(x.shape[1]),x[:n].T@(y[:n]-mean))
    predictions=x[n:]@coef+mean
    errors=np.abs(np.column_stack((predictions,np.full(len(holdout),mean),raw[n:]))-y[n:,None])
    # Compare imported ratings only on the same participants and fixtures.
    # Missing imported grades must never become zero-valued predictions.
    paired=defaultdict(list)
    for r,p,target in zip(holdout,predictions,y[n:]):
        v=r.get("vpg_baseline")
        if v is not None and np.isfinite(v) and v>0:
            paired[r["fixture"]].append([abs(p-target),abs(v-target)])
    vpg=None
    if paired:
        a,b=np.mean([np.mean(e,axis=0) for e in paired.values()],axis=0)
        vpg=dict(fixtures=len(paired),participants=sum(map(len,paired.values())),model_mae=float(a),vpg_mae=float(b))
    clusters=defaultdict(list)
    for r,e in zip(holdout,errors):
        clusters[r["fixture"]].append(e)
    group=np.array([np.mean(e,axis=0) for e in clusters.values()])
    rng=np.random.default_rng(seed)
    diffs=[]
    for _ in range(2000):
        e=group[rng.integers(len(group),size=len(group))].mean(axis=0)
        diffs.append(min(e[1:])-e[0])
    bounds=np.quantile(diffs,[.025,.975]).tolist()
    sensitivity=[]
    if len(group)>1:
        for i in range(len(group)):
            e=np.delete(group,i,axis=0).mean(axis=0)
            sensitivity.append(float(min(e[1:])-e[0]))
    disagreement=[float(np.ptp(list(r["scouts"].values()))) for r in holdout]
    return dict(status="shadow",fixtures=len(group),mae=dict(zip(("model","role","raw"),group.mean(axis=0).tolist())),
                improvement=bounds,weights=dict(zip(features,coef.tolist())),publication=False,
                vpg_comparison=vpg,mean_scout_range=float(np.mean(disagreement)),
                worst_leave_one_fixture_out=min(sensitivity) if sensitivity else None,
                holdout_bias=float(np.mean(predictions-y[n:])),role=rows[0]["role"],component=rows[0]["component"])
