"""Re-solve complete sensor files without any reference input or live writes.

The historical tracks are opened only after solving. Their direct samples are
a disagreement diagnostic, not labels. The frozen denominator also counts
live samples that a candidate stopped recognizing. Report neither as accuracy.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import time

import numpy as np
from scipy.optimize import linear_sum_assignment
from threadpoolctl import threadpool_limits

from .scouting.recognition import bind, gate
from .store import connect, context
from .tracking.solver import solve
from .tracking.timeline import CAMERA_OK, Timeline, checksum
from .vision.observations import Observations


LAB = Path(__file__).resolve().parents[1] / "siege-studio/validation/engine-v3-20261214"
FIXTURES = (1654168, 1664573, 1658000, 1656146, 1654215, 1664631, 1656068)


def quantiles(d):
    return [round(float(x), 3) for x in np.percentile(d, [50, 90, 99])] if len(d) else None


def disagreements(t, old):
    if (len(t.pts) != len(old.pts) or
            any(t.meta[k] != old.meta[k] for k in ("match_id","start_us","vod"))):
        raise ValueError("Unmatched recording range")
    mask = old.live
    valid = t.supported
    eligible = t.live & ~t.missing_kicker
    full = valid.all(1) & eligible
    ball = mask & old.direct[:,22] & valid[:,22]
    d = np.linalg.norm(t.xy[ball,22] - old.xy[ball,22], axis=1)
    # Slot numbers and kit order can differ between camera views. Compare
    # complete *unordered* sets, without using this mapping to identify anyone.
    frames = np.flatnonzero(mask & eligible & ~old.missing_kicker
                            & old.supported[:,:22].all(1) & valid[:,:22].all(1))
    pairs = []
    for tick in frames:
        delta = t.xy[tick,:22,None,:] - old.xy[tick,None,:22,:]
        cost = np.linalg.norm(delta,axis=2)
        pairs.append(cost[linear_sum_assignment(cost)])
    p = np.ravel(pairs)
    return dict(live=int(mask.sum()), lost_live=int((mask & ~t.live).sum()),
                added_live=int((~mask & t.live).sum()), supported=int((full & mask).sum()),
                direct=int((t.direct.all(1) & mask & eligible).sum()), ball_compared=len(d),
                ball_over_6m=int((d>6).sum()), ball_p50_p90_p99_m=quantiles(d),
                unordered_compared=len(p), unordered_over_2m=int((p>2).sum()),
                unordered_p50_p90_p99_m=quantiles(p))


def benchmark(name, *, folder=LAB, source="full03", database="provider02", fixtures=FIXTURES):
    base = folder.resolve(strict=True)
    dest = base/name
    if (not name or dest.resolve().parent != base or 1658021 in fixtures
            or len(set(fixtures)) != len(fixtures)):
        raise ValueError("Choose a new private destination and distinct eligible fixtures")
    dest.mkdir()
    reference = json.loads((base/"tracks-ref/index.json").read_bytes())
    rows = []
    totals, frozen = Counter(), Counter()
    with closing(connect(base/database/"vpg_intelligence.sqlite", read_only=True)) as db:
        for mid in fixtures:
            path = base/source/f"{mid}.npz"
            obs = Observations.load(path)
            if obs.meta["match_id"] != mid:
                raise ValueError("Measurements do not match fixture")
            ctx = context(db,mid)
            started = time.monotonic()
            track,timings = solve(obs)
            side,cues,audit = bind(track,obs,ctx)
            issues = gate(track,ctx,side,obs.meta)
            elapsed = time.monotonic() - started
            out = dest/f"{mid}.npz"
            sha = track.save(out)
            restored = Timeline.load(out,sha)
            stats = restored.summary()
            if (not np.array_equal(track.source,restored.source) or
                    stats["player_jumps"] or stats["ball_jumps"] or
                    not np.array_equal(track.live,restored.live) or out.stat().st_size>3.5*(1<<20)):
                raise AssertionError(f"Regression on {mid}: {stats}")
            direct = track.direct[track.live]
            row = dict(mid=mid, measured_sha=checksum(path), timeline_sha=sha,
                       bytes=out.stat().st_size, quality=stats, admission=issues,
                       side=side, votes=audit["votes"], bound=len(cues),
                       accounts=len({c.uid for c in cues}), total_s=round(elapsed,4), timers=timings,
                       player_direct=int(direct[:,:22].sum()), ball_direct=int(direct[:,22].sum()),
                       poses=int((track.live & ((track.flags&CAMERA_OK)!=0)).sum()),
                       height_known=int((np.isfinite(track.z)&track.live).sum()))
            if str(mid) in reference:
                historical = Timeline.load(base/"tracks-ref"/out.name,reference[str(mid)]["sha"])
                row["archive"] = disagreements(restored,historical)
                frozen.update({k:v for k,v in row["archive"].items() if isinstance(v,int)})
            totals.update({k:v for k,v in stats.items() if k not in ("match_id","longest")})
            totals.update({k:row[k] for k in ("player_direct","ball_direct","poses","bound","bytes")})
            totals["eligible"] += int(not issues)
            print(json.dumps(row),flush=True)
            rows.append(row)
    result = dict(source=source, cohort=rows, total=dict(totals), archive=dict(frozen),
                  seconds=round(sum(x["total_s"] for x in rows),4))
    (dest/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="cohort"}),flush=True)
    return result


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--name",required=True)
    cli.add_argument("--source",default="full03")
    cli.add_argument("--database",default="provider02")
    cli.add_argument("--fixtures",type=int,nargs="+",default=FIXTURES)
    with threadpool_limits(limits=1):
        benchmark(**vars(cli.parse_args()))
