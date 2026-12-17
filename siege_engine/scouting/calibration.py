"""Fixture-excluded calibration with bounded work per season.

The archive can contain thousands of match reports. For small cohorts every
fixture is held out individually. Beyond that point, one outer fold is held
out at a time. Neither fitting nor its inner validation sees the target game.
The scorer uses oriented Clubs observations only.
"""
from dataclasses import dataclass

import numpy as np

from siege_ai_v2.scouting_value import features,fit,probability


@dataclass(frozen=True)
class Fitted:
    report: dict
    beta: np.ndarray | None = None
    mask: np.ndarray | None = None


class Calibration:
    def __init__(self,blocks,kind):
        self.minimum={"chances":200,"controls":300}[kind]
        self.kind=kind
        self.radius=7.5 if kind=="chances" else 13.
        games=sorted(blocks)
        # Fold membership may depend on the fixture id, never on a shot,
        # a target value, the number of visible actions, or a player name.
        self.folds={mid:(i if len(games)<=32 else i%12) for i,mid in enumerate(games)}
        data=[(mid,x,y,label) for mid in games for x,y,label in blocks[mid].get(kind,())]
        for mid,x,y,label in data:
            if not (0<=x<=105 and 0<=y<=68 and label in (0,1)):
                raise ValueError("Invalid Clubs opportunity")
        self.matches=np.array([r[0] for r in data],np.int64)
        self.split=np.array([self.folds[k] for k in self.matches],np.int32)
        self.target=np.array([r[3] for r in data],float)
        self.points=np.array([r[1:3] for r in data],float).reshape(-1,2)
        self.x=np.array([features(x,y) for x,y in self.points],float).reshape(-1,3)
        self.cache={}
        self._predictions={}
        self._support_index=None
        self.summary=self.model().report

    def model(self,exclude=None):
        fold=self.folds.get(exclude,-1)
        if fold not in self.cache:
            self.cache[fold]=self._fit(self.split!=fold)
        return self.cache[fold]

    def _fit(self,mask):
        ids=self.matches[mask]
        y=self.target[mask]
        games,indices,counts=np.unique(ids,return_counts=True,return_inverse=True)
        yes=int(y.sum())
        meta=dict(fixtures=len(games),samples=len(ids),goals=yes,minimum=self.minimum,
                  target="goal" if self.kind=="chances" else "shot_within_8s",
                  available=False)
        def decline(reason):
            return Fitted(dict(meta,reason=reason))
        if len(ids)<self.minimum:
            return decline("sample")
        if (len(games)<12 or min(yes,len(y)-yes)<20 or
                any(len(np.unique(ids[y==v]))<7 for v in (0,1))):
            return decline("outcome_support")
        x=self.x[mask]
        w=np.minimum(1.,2.*np.median(counts)/counts[indices])
        estimated=np.empty_like(y)
        baseline=np.empty_like(y)
        for group in np.array_split(games,min(len(games),12)):
            test=np.isin(ids,group)
            train=~test
            if np.unique(y[train]).size<2:
                return decline("empty_fold")
            coeff=fit(x[train],y[train],w[train])
            estimated[test]=probability(x[test]@coeff)
            baseline[test]=np.average(y[train],weights=w[train])
        if not np.isfinite(estimated).all():
            return decline("non_finite")
        loss=lambda predictions:float(np.average((predictions-y)**2,weights=w))
        actual,reference=loss(estimated),loss(baseline)
        bias=float(np.average(estimated-y,weights=w))
        meta.update(brier=round(actual,6),baseline=round(reference,6),bias=round(bias,6))
        if actual>=reference*.98 or abs(bias)>.04:
            return decline("validation")
        coeff=fit(x,y,w)
        if (not np.isfinite(coeff).all() or
                np.dot(features(95.,34.),coeff)<=np.dot(features(80.,34.),coeff) or
                np.dot(features(93.,34.),coeff)<np.dot(features(93.,53.),coeff)):
            return decline("geometry")
        meta["available"]=True
        return Fitted(meta,coeff,mask)

    def _supported(self,fitted,x,y):
        """Find five local examples from two *training* games.

        For a large archive the same rare cell may contain many held-out
        examples. A short nearest-neighbour result can prove support, but
        cannot refute it without checking the rest of the open radius.
        """
        def sufficient(indices):
            delta=((self.points[indices,0]-x)**2+
                   (np.abs(self.points[indices,1]-34)-abs(y-34))**2)
            games=self.matches[indices][fitted.mask[indices] & (delta<self.radius**2)]
            return len(games)>=5 and np.any(games[1:]!=games[0])

        if len(self.points)<1024:
            return sufficient(slice(None))
        if self._support_index is None:
            from scipy.spatial import cKDTree
            folded=self.points.copy()
            folded[:,1]=np.abs(folded[:,1]-34.)
            self._support_index=cKDTree(folded)
        p=(x,abs(y-34.))
        # The final comparison above is kept identical to the small-cohort
        # test, including points exactly on the circle.
        radius=self.radius+1e-10
        _,near=self._support_index.query(p,k=16,distance_upper_bound=radius)
        seen=near[near<len(self.points)]
        if sufficient(seen):
            return True
        if len(seen)<len(near):
            return False
        all_near=self._support_index.query_ball_point(p,radius)
        return sufficient(np.asarray(all_near,dtype=np.intp))

    def predict(self,mid,point):
        if not self.summary["available"]:
            return None
        fitted=self.model(mid)
        if fitted.beta is None:
            return None
        x,y=map(float,point)
        if not (0<=x<=105 and 0<=y<=68):
            return None
        # Actor, provider and team views of a pass query the exact same
        # coordinates. Cache within this season and model only.
        key=(self.folds.get(mid,-1),x,y)
        if key not in self._predictions:
            if len(self._predictions)>=16384:
                self._predictions.clear()
            value=None
            if self._supported(fitted,x,y):
                value=float(probability(np.dot(features(x,y),fitted.beta)))
            self._predictions[key]=value
        return self._predictions[key]
