"""Fuse the single-frame colour reader with the temporal HUD detector.

The two models see the same pixels. Spatially overlapping peaks count once.
A limited causal quality window keeps a later kit change from rewriting play.
"""
from __future__ import annotations

import numpy as np


def _window(x,n=18):
    total=np.vstack([np.zeros((1,x.shape[1])),np.cumsum(x,axis=0)])
    end=np.arange(1,len(x)+1)
    start=np.maximum(0,end-n)
    return (total[end]-total[start])/(end-start)[:,None]


def _nearby(a,b,radius):
    """Squared HUD-pixel distances without creating a last-axis vector per pair."""
    dx = a[:,:,None,0].astype(np.float32) - b[:,None,:,0]
    dy = a[:,:,None,1].astype(np.float32) - b[:,None,:,1]
    np.square(dx, out=dx)
    np.square(dy, out=dy)
    dx += dy
    return dx < radius * radius


def _layout_votes(rows):
    """Reward unique markers which move coherently, penalise impossible counts."""
    if len(rows)<3:
        return np.empty(0)
    pair = _nearby(rows[1:], rows[:-1], 4.2)
    q = rows[:,:,2:4].astype(np.float32)
    dup = _nearby(rows,rows,2.95)
    keep = np.empty_like(q[1:-1],dtype=bool)
    for k in (0,1):
        score = q[:,:,k]
        unique = ~(dup & (score[:,:,None] < score[:,None,:])).any(2)
        clean = unique & (score>=125)
        before = (pair[:-1] & clean[:-2,None,:]).any(2)
        after = (pair[1:] & clean[2:,:,None]).any(1)
        keep[:,:,k] = before & after & unique[1:-1] & (score[1:-1]>=135)
    centre = q[1:-1]
    counts = (keep*np.clip((centre-115)/110,.2,1.)).sum(1)
    excess = ((q[1:-1]>=145).sum(1)-11).clip(min=0)
    rank = (np.minimum(counts,11).sum(1) + .4*np.minimum(counts.min(1),11)
            - 1.4*excess.sum(1))
    return rank


def _score(rank):
    # A fade at kickoff can mask the first ticks in a recording.
    return float(.6*np.mean(rank)+.4*np.percentile(rank,70)) if len(rank) else 0.


def layout_support(rows):
    return _score(_layout_votes(rows))


class Layout:
    """Identify the physical HUD before choosing its marker classifier.

    In some broadcasts a warp of a *flat* HUD happens to produce more peaks.
    Requiring coherent edges along both sides of the actual trapezoid prevents
    a systematic offset in every projected foot and every apparent ball height.
    Only numeric evidence from the bounded opening probe is retained.
    """
    modes = ("discs","triangles","white","tilted")

    def __init__(self, mode, *, perspective=False):
        self.perspective=perspective
        if perspective:
            self.modes=(*self.modes,"tilted_discs","tilted_white")
        if mode not in (*self.modes,"auto"):
            raise ValueError("Unknown radar layout")
        self.locked = mode!="auto"
        self.chosen = mode if self.locked else "discs"
        self.rows = []
        self.edges = []
        self.scores = {}
        self.votes = {k:np.empty(0) for k in self.modes}
        self.samples = 0
        self.trapezoid = False

    @staticmethod
    def tilted(mode):
        return mode.startswith("tilted")

    @staticmethod
    def reader(mode):
        return "triangles" if mode=="tilted" else mode.removeprefix("tilted_")

    def observe(self, indices, rows, classic, edges):
        if self.locked:
            raise ValueError("Layout probe already complete")
        self.rows.append((indices.copy(),rows,classic))
        self.edges.extend(np.asarray(edges).tolist())
        self.samples += len(indices)
        if self.samples < 48:
            return
        if self.samples >= 240 or self.samples//24 != (self.samples-len(indices))//24:
            self.choose()

    def choose(self):
        if self.locked or not self.samples:
            return
        edges = np.asarray(self.edges)
        contrast=edges[:,0] if self.perspective else edges
        tilted = bool(np.sum(contrast>=18)>=max(5,.12*len(edges)) and
                      np.percentile(contrast,90)>=21)
        if self.perspective:
            tilted |= int(edges[:,1].sum())>=max(5,.1*len(edges))
            self.trapezoid |= tilted
            tilted=self.trapezoid
        # A vote depends on the preceding and following frame only. Keep the
        # unresolved neighbour at each end and evaluate each interior row once.
        for mode, done in self.votes.items():
            rows = np.concatenate([r[mode] for _,r,_ in self.rows])
            self.votes[mode] = np.concatenate((done, _layout_votes(rows[len(done):])))
        scores = {mode:_score(choices) for mode,choices in self.votes.items()}
        self.scores = {k:round(v,3) for k,v in scores.items()}
        candidates = [m for m in self.modes if self.tilted(m)==tilted]
        self.chosen = max(candidates,key=scores.get)
        if tilted and self.chosen!="tilted" and scores[self.chosen]<scores["tilted"]+1.4:
            self.chosen="tilted"
        best = scores[self.chosen]
        # A visible edge can establish the physical plane during a fade,
        # before either team's marker type is recoverable. Keep measuring
        # the classifier until it has independent player observations.
        self.locked = bool((tilted and not self.perspective) or best>=9 or self.samples>=240 or
                           (best>=4 and self.samples>=96))

    def apply(self, temporal, classic):
        # The opening rows use the same calibration as the rest of the shot.
        self.choose()
        for indices,rows,single in self.rows:
            temporal[indices] = rows[self.chosen]
            classic[indices] = single[self.tilted(self.chosen)]
        self.rows.clear()


def fuse(classic,recovery):
    """Treat the temporal shape reader as the primary player measurement.

    The colour reader often sees opposite classes, lettering or pitch lines
    in the red and white layouts. It may add a missing glyph only when its
    own class has been spatially validated against the local temporal stream.
    Ball evidence stays available from both readers.
    """
    if len(classic)!=len(recovery):
        raise ValueError("Both radar grids must use the same presentation clock")
    out = np.zeros((len(classic),48,5),np.uint8)
    if not len(out):
        return out
    # Use one vote per location, even when two colour classes have a local
    # maximum on different sides of a single disc.
    pair_count = np.zeros((len(out),2))
    clean = np.array(classic[:,:,:5],copy=True)
    temporal = np.array(recovery[:,:,:5],copy=True)
    for begin in range(0,len(out),128):
        span = slice(begin,begin+128)
        k,r = clean[span],temporal[span]
        same = _nearby(k,r,2.9)
        near = same&(r[:,None,:,2:4].max(3)>=120)
        for c in (2,3):
            agree = same&(k[:,:,None,c]>=145)&(r[:,None,:,c]>=135)
            pair_count[span,c-2] = agree.any(2).sum(1)
            k[:,:,c][near.any(2)] = 0
        # Temporal agreement on the ball is useful, but never mint a second
        # ball for a single point. Preserve the stronger centre.
        match = same&(k[:,:,None,4]>95)&(r[:,None,:,4]>95)
        shared = np.where(match,r[:,None,:,4],0).max(2)
        q = np.maximum(shared,k[:,:,4]).astype(np.int16)
        k[:,:,4] = np.minimum(255,q+match.any(2)*14)
        r[:,:,4][match.any(1)] = 0
    reliable = _window(pair_count)>=.52*np.maximum(7,_window((classic[:,:,2:4]>145).sum(1)))
    # An entire weak channel is not a licence to reverse team colours.
    clean[:,:,2:4] = (clean[:,:,2:4]*np.where(reliable[:,None,:],.81,.36)).round()
    merged = np.concatenate((temporal,clean),axis=1)
    strength = merged[:,:,2:5].max(2).astype(np.int16)
    order = np.argsort(-strength,axis=1,kind="stable")[:,:48]
    out[:] = np.take_along_axis(merged,order[:,:,None],axis=1)
    return out


def tilted_opponents(rows,images):
    """Use the original rim filter only for a confirmed tilted white layout."""
    from siege_ai_v2.scouting_hud import assign_discs,white_discs
    for i,img in enumerate(images):
        discs=white_discs(img)
        if len(discs)<4:
            continue
        full=np.zeros((len(rows[i]),13),np.uint8)
        full[:,:5]=rows[i]
        result=assign_discs(full,discs)[:48,:5]
        rows[i]=0
        rows[i,:len(result)]=result
    return rows
