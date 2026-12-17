"""Trace identity evidence only along physically unambiguous player tracklets."""
from __future__ import annotations

from collections import Counter, defaultdict
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import numpy as np
from scipy.optimize import linear_sum_assignment

from siege_engine.tracking.smoother import runs


MARKERS = frozenset({"verified_marker", "calibrated", "nickname_marker", "broadcast", "controller"})
# Adjacent secondary name reads have the same strict exposure-only scope.
LOCAL_ONLY = MARKERS | {"paired_handle", "panel_shirt"}


@dataclass(frozen=True)
class Cue:
    slot: int
    uid: int
    tick: int
    kind: str
    strength: float = 1.
    direct: bool = True
    between_labels: bool = False


@dataclass(frozen=True)
class Credit:
    uid: int
    slot: int
    tier: int
    confidence: float
    tick: int
    kind: str
    first: int
    last: int
    count: int
    identity_start: int | None = None
    identity_end: int | None = None

    def proof(self):
        # Both intervals are half-open. The witness tick is separately stored
        # on the credit and can be outside an uninterrupted assignment.
        proof = dict(track_start=self.first,track_end=self.last,measurements=self.count)
        if self.identity_start is not None and self.identity_end is not None:
            proof.update(identity_start=self.identity_start,identity_end=self.identity_end)
        return proof


def directions(track):
    """Positive for team 0 attacking right. Use only consistent deep-player votes."""
    x = track.xy[:,:22,0]
    present = track.identity_supported[:,:22]
    small = np.where(present,x,500).reshape(len(x),2,11).min(2)
    large = np.where(present,x,-500).reshape(len(x),2,11).max(2)
    votes = np.zeros(len(x),np.int8)
    enough = present.reshape(len(x),2,11).sum(2).min(1) >= 6
    for side in (0,1):
        votes[enough & (small[:,side]<22)&(large[:,1-side]>83)&
              (small[:,side]+5<small[:,1-side])&(large[:,1-side]-5>large[:,side])] = 1-2*side
    bounds = np.flatnonzero(track.boundaries)
    answer = np.zeros_like(votes)
    for a,b in zip(bounds,np.r_[bounds[1:],len(votes)],strict=True):
        if not track.live[a]:
            continue
        v = votes[a:b]
        indexes = np.arange(len(v))
        lo,hi = np.maximum(0,indexes-60),np.minimum(len(v),indexes+61)
        prefix = np.r_[0,np.cumsum(v)]
        count = np.r_[0,np.cumsum(v!=0)]
        total = count[hi]-count[lo]
        sign = prefix[hi]-prefix[lo]
        answer[a:b] = np.where((total>=5)&(abs(sign)>=total*.90),np.sign(sign),0)
    return answer


def tracklets(track):
    """Split on camera boundaries, jumps, a genuine crossing or sensor ambiguity."""
    # Crossing checks compare coordinates on both sides of each cut.
    # A display-only sample must not change another player's fragment.
    track = track.analysis_view()
    xy = track.xy[:,:22]
    valid = track.identity_supported[:,:22]
    disputed = ((track.disputes[:,None]>>np.arange(22,dtype=np.uint32))&1) != 0
    valid = valid & ~disputed
    cuts = track.boundaries[:,None] | ~valid
    cuts[1:] |= ~valid[:-1] | (np.linalg.norm(np.diff(xy,axis=0),axis=-1)>3.5)
    for start in (0,11):
        j = slice(start,start+11)
        delta = xy[:,j,None]-xy[:,None,j,:]
        close = ((delta**2).sum(-1)<.9**2) & valid[:,j,None]&valid[:,None,j]
        crossed = ((delta[1:]*delta[:-1]).sum(-1)<0)&(close[1:]|close[:-1])
        cuts[1:,j] |= crossed.any(2)
    index = np.cumsum(cuts,axis=0,dtype=np.int32)*22+np.arange(22,dtype=np.int32)
    index[~valid] = -1
    return index


def report_cues(summary, data):
    """Import witnessed nameplate pixels once, never a derived event as an observation.

    The legacy spell and focus summaries select a source for an entire span.
    Its first/last tick can actually be supported by a different, weaker cue.
    Replaying those summaries as new observations could promote a controller
    learned from a nickname into a direct name reading or bypass its checks.
    """
    name = data.get("nameplates") or {}
    if (name.get('orientation') is not None and summary.get('orientation') is not None
            and name['orientation'] != summary['orientation']):
        return
    fields = [("intervals", "handle"), ("text_windows", "text"),
              ("nickname_windows", "nickname"), ("palette", "calibrated"),
              ("broadcast", "broadcast")]
    frames = data.get("frames")
    blocked = {(t, j) for j, ticks in name.get("blocked_ticks", ()) for t in ticks}
    withdrawn = {int(uid) for uid, p in summary.get("players", {}).items() if p.get("withdrawn")}
    withdrawn.update(int(uid) for uid in name.get("withdrawn", ()))
    points = {}
    owners = defaultdict(set)
    places = defaultdict(set)
    for field, default in fields:
        windows = name.get(field, ())
        if field == "broadcast":
            windows = (windows or {}).get("windows", ())
        for row in windows:
            if not isinstance(row, dict) or not all(k in row for k in ("slot", "uid", "ticks")):
                continue
            uid, slot = int(row["uid"]), int(row["slot"])
            ticks = sorted(set(map(int, row["ticks"])))
            if (len(ticks) < 2 or not 0 <= slot < 22 or uid in withdrawn or row.get("conflict")
                    or row.get("withdrawn") or ticks[0] < row.get("start", 0)
                    or ticks[-1] >= row.get("end", ticks[-1] + 1)):
                continue
            kind = row.get("source") or default
            if field == "palette":
                tests = (name.get("palette_tests") or {}).get(str(row.get("colour")), {})
                if (row.get("checks", 0) < 3 or row.get("training", 0) < 6
                        or tests.get("uid") != uid or tests.get("disagreed", 0)
                        or tests.get("agreed", 0) < 3 or tests.get("observed", 1) != 1):
                    continue
                kind = "nickname_marker" if kind == "nickname" else "calibrated"
            if field == "text_windows" and kind == "shirt" and not row.get("confirming_participants"):
                continue
            # A mixed window does not say which individual ticks were exact.
            direct = field == "intervals" or (field == "text_windows" and kind == "handle"
                                                and row.get("exact_ticks") == len(ticks))
            for t in ticks:
                if t < 0:
                    continue
                if frames is not None:
                    if t >= len(frames):
                        continue
                    f = frames[t]
                    if (not f.get("live") or f.get("supplemental_pose") or f.get("stop")
                            or f.get("review_phase") or f.get("restart") or f.get("throw_fit")
                            or f.get("net_fit") or slot in f.get("track_dispute", ())):
                        continue
                owners[t, slot].add(uid)
                places[t, uid].add(slot)
                if (t, slot) in blocked:
                    # Suppression removes support but cannot make a simultaneous
                    # reading of this account on another body unambiguous.
                    continue
                cue = Cue(slot, uid, t, kind, .8 if field == "palette" else .95, direct)
                key = (t, slot, uid)
                previous = points.get(key)
                if previous is None or (cue.direct, cue.strength) > (previous.direct, previous.strength):
                    points[key] = cue
    for (tick, slot, uid), cue in points.items():
        if len(owners[tick, slot]) == len(places[tick, uid]) == 1:
            yield cue


def keeper_cues(track, direction, roster):
    """Visual role evidence needs a unique match keeper and a persistent isolated box occupant."""
    direct = track.direct
    available = track.identity_supported
    for side in (0,1):
        keepers = [int(u) for u,p in roster.items() if p["side"]==side and p["role"]=="GK"]
        if len(keepers)!=1 or sum(p["side"]==side for p in roster.values())!=11:
            continue
        slots = np.arange(side*11,side*11+11)
        sign = direction*(1-2*side)
        p = track.xy[:,slots]
        from_goal = np.where(sign[:,None]>0,p[:,:,0],105-p[:,:,0])
        distance = np.hypot(from_goal,p[:,:,1]-34)
        present = available[:,slots]
        disputed = ((track.disputes[:,None]>>slots.astype(np.uint32))&1) != 0
        visible = direct[:,slots] & present & ~disputed
        full_side = visible.all(1)
        goal_area = (from_goal>=0)&(from_goal<=5.5)&(abs(p[:,:,1]-34)<=9.16)
        distance[~present] = 999
        best = distance.argmin(1)
        idx = np.arange(len(best))
        nearest = distance[idx,best]
        runner_up = np.partition(distance,1,axis=1)[:,1]
        confident = ((sign!=0)&(nearest<13.)&(runner_up>nearest+5.5)&
                     (present.sum(1)>=9)&visible[idx,best]&~track.blocked)
        for k in range(11):
            good = confident & (best==k)
            # Multiple independent positions. Repeated static setup graphics do not count.
            for a,b in runs(good):
                if b-a<6 or track.boundaries[a+1:b].any():
                    continue
                # A centre back can carry the ball out while the goalkeeper
                # is invisible. Require a measured visit to the goal area or
                # a complete side on screen during this same isolated run.
                if not (goal_area[a:b,k].any() or full_side[a:b].any()):
                    continue
                if np.max(np.ptp(p[a:b,k],axis=0))<.32:
                    continue
                for t in range(int(a),int(b)):
                    yield Cue(k+side*11,keepers[0],t,"keeper_box",.76,False)


def _witness_bounds(track, direct):
    """Keep anonymous motion, but break name continuity at sustained loss of the feet."""
    missing = ~direct[:, :22]
    loss = missing[1:] & missing[:-1]
    blocked = np.broadcast_to(track.blocked[:,None],missing.shape).copy()
    blocked[1:] |= loss
    blocked[:-1] |= loss
    tick = np.arange(len(blocked),dtype=np.int32)[:,None]
    left = np.maximum.accumulate(np.where(blocked,tick+1,0),axis=0)
    right = np.minimum.accumulate(np.where(blocked,tick-1,len(blocked)-1)[::-1],axis=0)[::-1]
    return left,right


class Attribution:
    def __init__(self, track, roster, cues=(), *, allow_keeper=True):
        track = track.analysis_view()
        self.track = track
        self.roster = {int(k):v for k,v in roster.items()}
        self.index = tracklets(track)
        self.direction = directions(track)
        self.credits = {}
        self.refused = Counter()
        self.by_uid = Counter()
        self.direct = track.direct
        self.blocked = track.blocked
        self.seg_id = np.cumsum(track.boundaries, dtype=np.int32)
        self.segment_bindings = {}
        self._fragment_direct_uids = defaultdict(set)
        self._tick_direct_slots = defaultdict(set)
        if allow_keeper:
            from itertools import chain
            cues = chain(cues,keeper_cues(track,self.direction,self.roster))
        self._assign(cues)

    def _assign(self,cues):
        # Deduplicate different readings of the same pixels before stacking evidence.
        seen = {}
        seg_cands = defaultdict(set)
        seg_conf = {}
        n = len(self.index)
        for cue in cues:
            if (cue.uid not in self.roster or not 0<=cue.slot<22 or not 0<=cue.tick<n
                    or self.roster[cue.uid].get("withheld") or cue.strength<=0
                    or (cue.kind in LOCAL_ONLY and
                        (cue.direct or self.roster[cue.uid].get("role")=="GK"))
                    or self.roster[cue.uid]["side"]!=cue.slot//11):
                self.refused["unbound"] += 1
                continue
            if cue.kind == "global_ilp":
                sid = int(self.seg_id[cue.tick])
                seg_cands[sid, cue.slot].add(cue.uid)
                seg_conf[sid, cue.slot, cue.uid] = max(seg_conf.get((sid, cue.slot, cue.uid), 0.0), float(cue.strength))
                continue
            fragment = int(self.index[cue.tick,cue.slot])
            if fragment<0 or self.blocked[cue.tick] or not self.direct[cue.tick,cue.slot]:
                continue
            k = fragment,cue.uid,cue.tick
            if k not in seen or (cue.direct,cue.strength)>(seen[k].direct,seen[k].strength):
                seen[k] = cue
        groups = defaultdict(lambda:defaultdict(list))
        witnessed = defaultdict(lambda:defaultdict(set))
        for (f,u,t),cue in seen.items():
            groups[f][u].append(cue)
            if cue.direct:
                witnessed[u][t].add(cue.slot)
                self._fragment_direct_uids[f].add(u)
                self._tick_direct_slots[t, u].add(cue.slot)
        # Register unambiguous per-segment global ILP bindings (never leaks across camera cuts!)
        used_in_seg = defaultdict(set)
        for (sid, sl), uids in sorted(seg_cands.items()):
            if len(uids) == 1:
                uid = next(iter(uids))
                if uid not in used_in_seg[sid]:
                    self.segment_bindings[sid, sl] = (uid, round(seg_conf[sid, sl, uid], 4))
                    used_in_seg[sid].add(uid)
        spans = {}
        for j in range(22):
            idx = self.index[:,j]
            change = np.r_[0,np.flatnonzero(np.diff(idx)!=0)+1,n]
            for a,b in zip(change[:-1],change[1:],strict=True):
                if idx[a] in groups:
                    spans[int(idx[a])] = (int(a),int(b),j)
        # Separate overlapping tracklets into elementary intervals. A player
        # can transfer after a cut, never simultaneously occupy two slots.
        times = {}
        for fragment,people in groups.items():
            for uid,readings in people.items():
                readings.sort(key=lambda c:c.tick)
                times[fragment,uid] = [c.tick for c in readings]
                if len(readings)<2:
                    self.refused["single"]+=1
        # A conflicting direct reading is an identity break, regardless of which
        # label happens to have more votes later in the same tracklet.
        candidates = defaultdict(list)
        for fragment,people in groups.items():
            a,b,j = spans[fragment]
            for uid,readings in people.items():
                if len(readings)<2:
                    continue
                span = 18 if all(c.kind=="keeper_box" for c in readings) else 30
                lo,hi = max(a,readings[0].tick-span),min(b,readings[-1].tick+span+1)
                for tick in range(lo,hi):
                    candidates[tick].append((fragment,j,uid))
        # Even a single direct read that is too sparse to name another slot
        # rules out extending this account across it. Two conflicting reads
        # on one frame disqualify both alternatives.
        other_slots = {(u, j): sorted(t for t, places in witnessed[u].items() if places != {j})
                       for u, j in {(c.uid, c.slot) for c in seen.values()}}
        other_people = {(f,u): sorted(c.tick for v, readings in people.items() if v != u
                                      for c in readings if c.direct)
                        for f, people in groups.items() for u in people}
        assignments = defaultdict(list)
        blocked = self.blocked
        left_limit, right_limit = _witness_bounds(self.track,self.direct)
        for tick in sorted(candidates):
            items = candidates[tick]
            slots = sorted({j for _,j,_ in items})
            users = sorted({u for _,_,u in items})
            weights = np.zeros((len(slots),len(users)+len(slots)))
            meta = {}
            for fragment,j,uid in items:
                readings = groups[fragment][uid]
                ts = times[fragment,uid]
                lo = max(tick-36,int(left_limit[tick,j]))
                hi = min(tick+36,int(right_limit[tick,j]))
                if lo > hi:
                    continue
                contrary = other_people[fragment,uid]
                cross_gap = False
                if contrary:
                    p = bisect_left(contrary,tick)
                    if ((p and contrary[p-1] >= max(lo,tick-24))
                            or (p < len(contrary) and contrary[p] <= min(hi,tick+24))):
                        self.refused["conflict"] += 1
                        continue
                    # A foot loss can separate two actual witnesses, but
                    # removing one of them must not transfer its nearby
                    # actions to an earlier name by extrapolation.
                    cross_gap = ((p > 0 and contrary[p-1] >= tick-24)
                                 or (p < len(contrary) and contrary[p] <= tick+24))
                    if p:
                        lo = max(lo, contrary[p-1]+1)
                    if p < len(contrary):
                        hi = min(hi, contrary[p]-1)
                obstructions = other_slots[uid, j]
                if obstructions:
                    p = bisect_left(obstructions, tick)
                    if p < len(obstructions):
                        if obstructions[p] == tick:
                            self.refused["conflict"] += 1
                            continue
                        hi = min(hi, obstructions[p]-1)
                    if p:
                        lo = max(lo, obstructions[p-1]+1)
                nearby = readings[bisect_left(ts,lo):bisect_right(ts,hi)]
                if len(nearby)<2:
                    continue
                # Held-out names contradicted marker extrapolation after
                # pointer loss. Only the original calibrated archive may fill
                # a tightly bracketed, still measured gap of the same kind.
                if any(c.kind in LOCAL_ONLY for c in nearby):
                    named = [c for c in nearby if c.kind not in LOCAL_ONLY]
                    if len(named) >= 2:
                        nearby = named
                    else:
                        if blocked[tick] or not self.direct[tick, j]:
                            continue
                        markers = [c for c in nearby if c.kind in LOCAL_ONLY]
                        if len(markers) < 2:
                            continue
                        left = next((c for c in reversed(markers) if c.tick <= tick), None)
                        right = next((c for c in markers if c.tick >= tick), None)
                        if not left or not right or left.kind != right.kind:
                            continue
                        if left.tick != tick:
                            if (left.kind not in ("calibrated", "nickname_marker")
                                    or tick-left.tick > 2 or right.tick-tick > 2
                                    or blocked[left.tick:right.tick+1].any()
                                    or not self.direct[left.tick:right.tick+1,j].all()):
                                continue
                        nearby = [c for c in markers if c.kind == left.kind]
                        if len(nearby) < 2:
                            continue
                # A freshly read shirt or display name cannot corroborate a
                # lone handle. Keep weak evidence only on its own exposures
                # or in a gap bracketed by labels within one 3 Hz sample.
                # Legacy report cues retain their original evidence scope.
                if any(c.between_labels for c in nearby):
                    other=[c for c in nearby if not c.between_labels]
                    local=[c for c in nearby if c.between_labels]
                    if len(other)>=2:
                        nearby=other
                    elif (len(local)>=2 and any(0<=tick-c.tick<=2 for c in local)
                          and any(0<=c.tick-tick<=2 for c in local)):
                        nearby=local
                    else:
                        continue
                best = min(nearby,key=lambda c:(abs(c.tick-tick),not c.direct,-c.strength))
                if cross_gap and not (best.direct and best.tick == tick
                                      and sum(c.direct for c in nearby) >= 2):
                    self.refused["conflict"] += 1
                    continue
                if abs(tick-best.tick)>(18 if best.kind=="keeper_box" else 30):
                    continue
                i,k = slots.index(j),users.index(uid)
                value = (best.strength + min(6,len(nearby))*.065 +
                         .45*(best.direct and best.tick==tick) - .014*abs(tick-best.tick))
                weights[i,k] = value
                meta[i,k] = best,nearby,fragment
            ii,jj = linear_sum_assignment(-weights)
            for i,k in zip(ii,jj,strict=True):
                if (i,k) not in meta or weights[i,k] < .61:
                    continue
                if (np.sum(weights[i] >= weights[i,k]-.17)>1 or
                        np.sum(weights[:,k] >= weights[i,k]-.17)>1):
                    self.refused["tie"]+=1
                    continue
                best,nearby,fragment = meta[i,k]
                a,b,j = spans[fragment]
                tier = 1 if best.direct and best.tick==tick and sum(c.direct for c in nearby)>=2 else 2
                confidence = best.strength*max(.60,1-.012*abs(tick-best.tick))
                assignments[j].append((tick,fragment,users[k],tier,round(confidence,4),
                                       best.tick,best.kind,len(nearby)))
                self.by_uid[users[k]]+=1
        # Only now do we know the actual uninterrupted interval after all
        # refusals, ties, track breaks and per-tick one-to-one assignment.
        for j, rows in assignments.items():
            start = 0
            while start < len(rows):
                first, fragment, uid = rows[start][:3]
                stop = start + 1
                while (stop < len(rows) and rows[stop][0] == first + stop - start
                       and rows[stop][1] == fragment and rows[stop][2] == uid):
                    stop += 1
                last = first + stop - start
                a, b, _ = spans[fragment]
                for tick, _, _, tier, confidence, cue_tick, kind, count in rows[start:stop]:
                    self.credits[tick,j] = Credit(uid,j,tier,confidence,cue_tick,kind,
                                                 a,b,count,first,last)
                start = stop
        # Count supported live ticks covered by per-segment global bindings
        if self.segment_bindings:
            sup = self.track.identity_supported
            live = self.track.live
            per_uid_cov = Counter()
            for (sid, sl), (uid, _conf) in self.segment_bindings.items():
                mask = (self.seg_id == sid) & live & (~self.blocked) & sup[:, sl]
                per_uid_cov[uid] += int(np.sum(mask))
            for uid, cov in per_uid_cov.items():
                if cov > self.by_uid[uid]:
                    self.by_uid[uid] = cov

    def _segment_credit(self, tick, slot):
        if not self.segment_bindings:
            return None
        sid = int(self.seg_id[tick])
        bind = self.segment_bindings.get((sid, slot))
        if bind is None:
            return None
        if not (self.track.live[tick] and not self.blocked[tick] and self.track.identity_supported[tick, slot]):
            return None
        uid, conf = bind
        frag = int(self.index[tick, slot])
        if frag >= 0 and any(u != uid for u in self._fragment_direct_uids.get(frag, ())):
            return None
        if any(s != slot for s in self._tick_direct_slots.get((tick, uid), ())):
            return None
        return Credit(uid, slot, 2, conf, int(tick), "global_ilp", 0, len(self.index), 1)

    def at(self,tick,slot,*,measured=True):
        if slot is None or tick is None or not 0<=tick<len(self.index) or not 0<=slot<22:
            return
        if measured and not self.direct[tick,slot]:
            return self._segment_credit(tick, slot)
        hit = self.credits.get((tick,slot))
        if hit is not None:
            return hit
        return self._segment_credit(tick, slot)

    def follows(self,a,b,slot):
        return bool(0<=a<=b<len(self.index) and self.index[a,slot]>=0 and
                    self.index[a,slot]==self.index[b,slot])
