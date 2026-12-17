"""Typical outfield spacing during supported controls in Clubs 11v11.

Align sets of positions independently in each observation. The ten
locations describe recurring space, never assigned player roles or a
static formation. See Bialkowski et al. (2016) and SoccerCPD (2022).
"""
from collections import Counter
import numpy as np
from scipy.optimize import linear_sum_assignment

MIN_STATES=8
SEPARATION=10  # At most one observation per 1.67 s, per team and phase.


def snapshot(pitch,t,side):
    own=slice(side*11,side*11+11)
    p=pitch.oriented(t,side)
    if p is None or pitch.segment[t]<0:return
    q=p[own]
    direct=pitch.direct[t,own]
    if (len(q)!=11 or not pitch.known[t,own].all() or int(direct.sum())<9
        or not np.isfinite(q).all() or np.any(q<0) or np.any(q>[105.,68.])):return
    order=np.argsort(q[:,0],kind="stable")
    last,second=order[:2]
    # The deepest player could be an outfielder in a broken shape.
    # Require central, separated, observed cover before removing anyone.
    if (not direct[last] or not direct[second] or q[last,0]>33 or abs(q[last,1]-34)>17
        or q[second,0]-q[last,0]<4):return
    xy=q[order[1:]]
    centre=xy.mean(axis=0)
    return dict(at=int(t),sign=pitch.sign_for(t,side),direct=int(direct.sum()),
                centre=centre,relative=xy-centre,anchor=q[last],
                width=float(np.ptp(xy[:,1])),length=float(np.ptp(xy[:,0])),
                depth=float(xy[0,0]),narrow=int((np.abs(xy[:,1]-34)<=12).sum()))


def sample(pitch,spells,side,attack):
    """Select an opportunity before testing whether its shape is visible.

    Sampling repeatedly until an attractive shape appears would condition
    the denominator on spacing. The same opportunity counts for each club.
    """
    next_t=0
    eligible=0
    points=[]
    for s in spells:
        t=s["first"]
        if (not s["eligible"] or not s["measured_first"] or t<next_t
                or (s["slot"]//11==side)!=attack):continue
        eligible+=1
        next_t=t+SEPARATION
        row=snapshot(pitch,t,side)
        if row:
            owner=s["slot"]
            if pitch.direct[t,owner]:
                row["half"]="own" if pitch.oriented(t,side)[owner,0]<52.5 else "opponent"
            points.append(row)
    return points,eligible


def align(template,values):
    """One-to-one minimum total Euclidean distance to centroid-relative roles."""
    costs=np.linalg.norm(values[:,None,:,:]-template[None,:,None,:],axis=-1)
    permutation=np.array([linear_sum_assignment(c)[1] for c in costs])
    return np.take_along_axis(values,permutation[:,:,None],axis=1)


def fit(values):
    """Robust alternating assignment with deterministic, observed starts."""
    if len(values)<1:raise ValueError("at least one observation required")
    # Seed with actual observations close to typical spread in both axes.
    # A smeared median of x-ranks often puts both wings in the middle.
    span=np.ptp(values,axis=1)
    delta=span-np.median(span,axis=0)
    examples=np.argsort((delta**2).sum(1),kind="stable")[:4]
    best=None
    for i in examples:
        template=values[i].copy()
        for _ in range(10):
            rows=align(template,values)
            update=np.median(rows,axis=0)
            update-=update.mean(axis=0)
            if np.max(np.abs(update-template))<.025:
                template=update
                break
            template=update
        rows=align(template,values)
        residual=np.linalg.norm(rows-template,axis=-1)
        loss=float(np.minimum(residual,15.).mean())
        if best is None or loss<best[0]:best=(loss,template,residual)
    return best[1:]


def point(row):
    return [round(float(z),1) for z in row]


def summarise(rows,eligible):
    n=len(rows)
    out=dict(eligible=eligible,n=n,all_direct=sum(q["direct"]==11 for q in rows))
    if n<MIN_STATES:return out
    for k in ("width","length","depth","narrow"):
        out[k]=round(float(np.median([q[k] for q in rows])),1)
    out["zones"]={}
    for zone in ("own","opponent"):
        part=[row for row in rows if row.get("half")==zone]
        stats=dict(n=len(part))
        if len(part)>=MIN_STATES:
            for k in ("width","length","depth"):
                stats[k]=round(float(np.median([q[k] for q in part])),1)
        out["zones"][zone]=stats
    xy=np.array([q["relative"] for q in rows])
    template,residual=fit(xy)
    centre=np.median([q["centre"] for q in rows],axis=0)
    points=template+centre
    if np.any(points<0) or np.any(points>[105.,68.]):return out
    # Prefer the nearest *real* shape near the typical team depth. A
    # translated template alone could put the example in either box.
    loss=residual.mean(1)+.4*np.linalg.norm(np.array([q["centre"] for q in rows])-centre,axis=1)
    example=int(np.argmin(loss))
    ticks=[q["at"] for q in rows]
    half=Counter(q["sign"] for q in rows)
    out.update(points=[point(p) for p in points],
               deepest=point(np.median([q["anchor"] for q in rows],axis=0)),
               spread=[round(float(m),1) for m in np.median(residual,axis=0)],
               centre=point(centre),at=ticks[example],directions=[half[1],half[-1]],
               median_error=round(float(np.median(residual)),1))
    return out


def describe(pitch,control,side):
    return {phase:summarise(*sample(pitch,control["spells"],side,phase=="attack"))
            for phase in ("attack","defend")}


def examples(pitch,teams):
    from .scouting_sequences import team_play,step
    for team in teams:
        side=team["side"]
        for phase,row in team.get("structure",{}).items():
            if "at" not in row:continue
            t=row["at"]
            a,b=t,t+1
            while a>t-9 and pitch.continuous(a-1,t):a-=1
            while b<=t+9 and pitch.continuous(t,b):b+=1
            name="Shape in possession" if phase=="attack" else "Defensive shape"
            detail=(f"A view close to the usual spacing across {row['n']} of {row['eligible']} "
                    f"observed controls. Median outfield width {row['width']:g} m, "
                    f"length {row['length']:g} m.")
            e=team_play("Team shape","shape",name,detail,side,a,b,4)
            e.update(phase_key=phase,at=t,focus=[],steps=[step(t,"Spacing",detail)])
            yield e
