"""Evaluate without touching any installed app data or existing validation runs."""
from collections import Counter
from datetime import datetime, timezone
from functools import partial
import json
from time import perf_counter
from .baseline import LAB
from .check_fragment_motion import experiment, load
from .check_nexo_holdout import load as other
from .check_star_identity import page
from .shadow_tracks import join
from .replay_motion import distance


def inputs(name):
    if name == "noir":
        data, peer, live, cuts, raw = load()
    else:
        raw, _, live, cuts, start = other(1654168)
        data = page(LAB/"seven-mindset.html")
        if data["solo"]["start"] != start:
            raise ValueError("Wrong source offset")
        peer = {}
    return data["solo"], raw, live, cuts, peer


def check():
    folder = LAB / datetime.now(timezone.utc).strftime("shadow-%Y%m%dT%H%M%S%fZ")
    folder.mkdir()
    print(folder, flush=True)
    reference = json.loads((LAB/"extended-evaluation.json").read_bytes())
    report = {}
    failures = []
    for name in ("mindset", "noir"):
        s, raw, live, cuts, peer = inputs(name)
        trace = []
        begin = perf_counter()
        paths = join(s, raw, live, cuts, trace=trace)
        stats = Counter()
        elapsed = perf_counter()-begin
        for w in paths:
            for t,p in enumerate(w["points"], w["end"]+1):
                stats["positions"] += 1
                if t in peer and len(group := peer[t][w["side"]]) >= 5:
                    stats["checked"] += 1
                    stats["near"] += any(distance(p,q) <= 1.6 for q in group)
        result = report[name] = dict(seconds=elapsed, natural=stats, links=len(paths),
            reasons=Counter(r["decision"] for r in trace), phases={}, regression={})
        (folder/f"{name}-links.json").write_text(json.dumps(paths))
        for phase in (12, 14, 5, 8, 2, 10):
            ref = reference[name]
            previous = ref["masked"] if phase == 12 else ref["pairs"].get(str(phase), {})
            before, after = Counter(), Counter()
            for n in range(1,7):
                capture = name == "mindset" and phase == 12 and n in (5,6)
                records = [] if capture else None

                def incident(ends, truth, links):
                    [src] = [k for (t,side,k),old in ends.items()
                             if (t,side,old) == (4746,0,1852)]
                    choices = [r for r in records if r["side"] == 0 and r["src"] == src]
                    result["regression"][n] = choices
                    if not {4747,4746+n} <= {r["start"] for r in choices}:
                        raise ValueError("Missing regression alternatives")

                trial = experiment(s,raw,live,cuts,n,pair=phase!=12,phase=phase,
                                   solver=partial(join,trace=records),
                                   observe=incident if capture else None)
                control = previous.get(str(n)) or experiment(s,raw,live,cuts,n,pair=True,phase=phase)
                before.update(control)
                after.update(trial)
                if trial["windows"] != control["windows"] or trial["wrong_exit"] or not trial["accepted"]:
                    failures.append([name,phase,n,"invalid population, wrong exit or no coverage"])
            result["phases"][phase] = dict(before=before, after=after)
            if after["accurate"] < before["accurate"] or after["accepted"]-after["accurate"] > before["accepted"]-before["accurate"]:
                failures.append([name,phase,"accuracy or coverage regression"])
            print(name,phase,after,flush=True)
        print(name, stats, flush=True)
    (folder/"scores.json").write_text(json.dumps(dict(fixtures=report, failures=failures), indent=2))
    if failures:
        raise SystemExit(f"Blocked: {failures}")


if __name__ == "__main__":
    check()
