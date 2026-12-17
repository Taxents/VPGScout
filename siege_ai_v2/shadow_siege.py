"""Audit pre-suppression candidates in missing viewer intervals. No inferred truth."""
from collections import Counter, defaultdict
import json
import numpy as np
from .baseline import LAB
from .check_star_identity import page
from .replay_motion import distance


def classify(peaks, symbol, occupied):
    # Same pre-association thresholds as colour_paths.solve. Candidates far
    # from the real player are possible even when labelled strong.
    reads = [(x,y,q,label) for x,y,q,total,label,best,other in peaks
             if q >= 22 and q >= .55*best and total >= other]
    if not reads:
        return "below_filter"
    free = [(x,y,q,label) for x,y,q,label in reads
            if all(distance((x,y),p) >= 1.7 for p in occupied)]
    if not free:
        return "occupied"
    strong = [p for p in free if p[2] >= 135 and p[3] == symbol]
    return "strong" if strong else "weak"


def audit():
    gaps = json.loads((LAB/"replay-ceiling-1658021.json").read_bytes())
    data = page(LAB/"peak-review.html")
    tr = data["tracking"]
    with np.load(LAB/"colour-peaks.npz") as pack:
        peaks = pack["values"]
        source_key = str(pack["track_key"])
        if (str(pack["vod"]) != data["vod"] or pack["start"] != tr["start"]
                or gaps["source"] != dict(vod=data["vod"],start=tr["start"],fps=tr["fps"])
                or tr["fps"] != 6 or peaks.shape != (len(tr["frames"]),11,6,7)):
            raise ValueError("Unaligned evidence")
    # Different run revisions. Test registration on high-score raw markers
    # independently by symbol and by half of the source recording.
    checks = defaultdict(Counter)
    for t, frame in enumerate(tr["frames"]):
        for k,x,y,_,q in frame["team"]:
            if q < .85:
                continue
            c = checks[f"{k}/{int(t >= len(peaks)//2)}"]
            c["total"] += 1
            c["matched"] += any(abs(u-x)<=1 and abs(v-y)<=1 and p>120
                                for u,v,p,*_ in peaks[t,k-4].tolist())
    if len(checks) != 22 or any(c["matched"] < .9*c["total"] for c in checks.values()):
        raise ValueError(f"Marker alignment failed {checks}")
    symbols = {s["role"]:s["symbol"] for s in tr["slots"] if s["symbol"] > 0}
    totals, roles, categories = Counter(), defaultdict(Counter), defaultdict(Counter)
    for gap in gaps["queue"]:
        k = symbols[gap["role"]]
        counts = Counter()
        for t in range(gap["first"], gap["last"]+1):
            occupied = [p[1:3] for p in tr["frames"][t]["team"] if p[0]!=k]
            counts[classify(peaks[t,k-4].tolist(),k,occupied)] += 1
        gap["candidates"] = counts
        roles[gap["role"]].update(counts)
        categories[gap["category"]].update(counts)
        totals.update(counts)
    if sum(totals.values()) != sum(gaps["missing"].values()):
        raise ValueError("Coverage mismatch")
    return dict(analysis_eligible=False, viewer_key=data["track_key"], peaks_key=source_key,
                alignment=checks, totals=totals, roles=roles, categories=categories, queue=gaps["queue"])


if __name__ == "__main__":
    print(json.dumps(audit(),indent=2))
