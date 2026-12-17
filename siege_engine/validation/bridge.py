"""Audit repeated OCR readings against the exact, immutable archived feet.

This is a numerical validation tool. It emits measured points and rejection
counts, never a new track, a rating, an event attribution or a publication.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math

import numpy as np

from ..vision.ocr_corpus import STYLE
from .exposure_match import aligned, localize


@dataclass(frozen=True)
class Read:
    index: int
    tick: int
    uid: int
    kind: str
    x: float
    y: float
    q: float
    identical: bool
    ctc_min: float


def readings(capture, rows, roster):
    """Recover positions only from the verified corpus, never from a result row."""
    crops = capture.crops
    seen = set()
    parsed = []
    for row in rows:
        i = row.get("index")
        uid = row.get("uid")
        kind = row.get("kind")
        q = row.get("q")
        whole = row.get("ctc_min")
        if (set(row) != {"index","uid","kind","q","identical","registered","ctc_min"}
                or type(i) is not int or not 0 <= i < len(crops["tick"]) or i in seen
                or type(uid) is not int or uid not in roster or uid <= 0
                or kind not in ("shirt","handle","display_name")
                or row["registered"] is not (kind=="handle") or type(row["identical"]) is not bool
                or type(q) not in (int,float) or not (.90 if kind == "handle" else .94) <= q <= 1.
                or type(whole) not in (int,float) or not math.isfinite(whole) or whole < -8.
                or crops["paired"][i] or crops["tick"][i]%2
                or (crops["style"][i] == STYLE["caption"]) != (kind == "shirt")):
            raise ValueError("Unbound or duplicated paired-reader exposure")
        seen.add(i)
        x,y = crops["xy"][i]
        parsed.append(Read(i,int(crops["tick"][i]),uid,kind,float(x),float(y),q,row["identical"],whole))
    return parsed


def _near(read, row, extent):
    return abs(row["x"]-read.x)<=extent and abs(row["y"]-read.y)<=extent


def _corroborate(read, source, teacher):
    """Earlier OCR on the same exposure can veto, but never supply a second tick."""
    prior = "absent"
    for row in source:
        if not _near(read,row,14):
            continue
        if (row["conflict"] or row["exact"] not in (None,read.uid)
                or row["candidate"] not in (None,read.uid)):
            return None
        if _near(read,row,5):
            if row["exact"] == read.uid:
                prior = "exact"
            elif row["candidate"] == read.uid and prior != "exact":
                prior = "proposed"
    confirmed = False
    for row in teacher:
        if not _near(read,row,14):
            continue
        if row.get("conflict") or row["uid"] != read.uid:
            return None
        if _near(read,row,5) and row["votes"]>=2 and row["q"]>=.90:
            confirmed = True
    return prior,confirmed


def inspect(capture, labels, bank, *, timing=aligned):
    """Locate all bodies before consulting the roster, and preserve contrary votes."""
    stats = Counter()
    rejects = []
    hits = defaultdict(list)
    tr = bank.track
    ready = bank.good & ~tr.blocked & ~tr.boundaries & np.isfinite(tr.camera).all(1) & (tr.camera[:,3]<=1.45)
    direct = tr.direct
    groups = bank.identity.index
    teacher = defaultdict(list)
    for row in capture.observations.reads:
        teacher[row["tick"]].append(row)
    by_time = defaultdict(list)
    for r in labels:
        by_time[r.tick].append(r)
    slots = defaultdict(set)
    people = defaultdict(set)
    veto = set()
    for t, batch in sorted(by_time.items()):
        stats["readings"] += len(batch)
        if not 2<=t<len(ready)-1 or not ready[t]:
            continue
        stats["pose"] += len(batch)
        frame = timing(capture,bank,t)
        if frame is None:
            continue
        stats["timing"] += len(batch)
        for r in batch:
            joined = localize(frame,bank.xy[t],bank.height[t],np.array([r.x,r.y]))
            if joined is None:
                continue
            j, fresh, old, support = joined
            j = int(j)
            u = r.uid
            f = int(groups[t,j])
            stats["matched"] += 1
            slots[t,u].add(j)
            people[t,j].add(u)
            entry = dict(index=r.index,t=t,j=j,u=u,fragment=f,body=fresh,archived=old,other_feet=support,
                         kind=r.kind,q=r.q,identical=r.identical,ctc_min=r.ctc_min,
                         source=int(tr.source[t,j]))
            if f<0 or not direct[t,j] or (t,j) in bank.blocked:
                stats["uncertain"] += 1
                continue
            part = bank.roster[u]
            reason = None
            previous = bank.identity.at(t,j)
            cross = _corroborate(r,bank.source.get(t,()),teacher[t])
            if part.get("withheld"):
                reason = "withheld"
            elif part["side"] != j//11:
                reason = "side"
            elif previous is not None and previous.uid != u:
                reason = "disagree"
                entry["other"] = previous.uid
            elif cross is None:
                reason = "conflict"
            elif any(z.uid!=u and abs(z.x-r.x)<=14 and abs(z.y-r.y)<=14 for z in batch):
                reason = "rival"
            if reason:
                veto.add((f,u))
                rejects.append(dict(entry,reason=reason))
                stats[reason] += 1
                continue
            prior,confirmed = cross
            hits[t,j,u].append(dict(entry,known=previous is not None,prior=prior,teacher=confirmed))
    out = []
    for (t,j,u), copies in hits.items():
        stats["duplicate"] += len(copies)-1
        if len(slots[t,u])!=1 or len(people[t,j])!=1 or (copies[0]["fragment"],u) in veto:
            stats["ambiguous"] += 1
            continue
        # A second detector's box around the same head is not a second exposure.
        row = max(copies,key=lambda x:(x["kind"]=="handle",x["identical"],x["q"],-x["index"]))
        out.append(row)
        stats["coincident"] += int(row["known"])
    stats["eligible"] = len(out)
    return dict(counts=stats,rejected=rejects,proposals=out)



def repeated(bank, report, *, board, require_reply=True, registered=False):
    """Require three distinct measured exposures on one uncontested body.

    Confirmability refers to a second independent reading of the same pixels
    or a complete registered handle spelled identically by both readers.
    Only the original read ticks are returned. No gap receives a name.
    """
    if board is not True:
        return []
    from ..scouting.archive_exposure import _bracket
    from ..scouting.attribution import Cue
    by_key = {}
    evidence = list(bank.cues)
    for (t,j), credit in bank.identity.credits.items():
        evidence.append(Cue(j,credit.uid,t,"existing",direct=False))
    for row in report["proposals"]+report["rejected"]:
        t,j,u = row["t"],row["j"],row["u"]
        evidence.append(Cue(j,u,t,"other",direct=False))
    for row in report["proposals"]:
        tag = row["kind"]=="handle" and row["identical"]
        if registered and not tag:
            continue
        if require_reply and not (tag or row["teacher"] or row["prior"]=="exact"):
            continue
        key = row["t"],row["j"],row["u"]
        if key in by_key:
            raise ValueError("Duplicate coalesced exposure")
        by_key[key] = row
    points = [(t,j,u,r["q"]) for (t,j,u),r in by_key.items()]
    grouped = _bracket(bank.track,bank.identity.index,points,evidence)
    return [by_key[c.tick,c.slot,c.uid] for c in grouped]
