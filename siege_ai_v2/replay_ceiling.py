"""Read-only upper bounds on replay visibility, never a tracking score."""
from collections import Counter, defaultdict
import json


def audit(rows, live, complete, source):
    missing = defaultdict(dict)
    if len(set(live)) != len(live) or len({r["role"] for r in rows}) != 11:
        raise ValueError("Expected distinct live samples and eleven unique roles")
    for row in rows:
        for gap in row["gaps"]:
            for t in range(gap["start"], gap["end"] + 1):
                if row["role"] in missing[t]:
                    raise ValueError("Overlapping gaps for one role")
                missing[t][row["role"]] = gap["category"]
    if missing.keys() - set(live) or len(live) - len(missing) != complete:
        raise ValueError("Gaps disagree with viewer")
    counts = Counter(c for frame in missing.values() for c in frame.values())
    scenarios = {c: {c} for c in counts}
    scenarios["Long + boundary"] = {"Long loss", "Play boundary"}
    # Rank individual gaps by the samples where fixing this role alone would
    # complete the side. Never sum overlapping windows as recovered footage.
    queue = []
    for row in rows:
        for g in row["gaps"]:
            a, b = g["start"], g["end"]
            alone = sum(len(missing[t]) == 1 for t in range(a, b + 1))
            second = int(source["start"] + a / source["fps"])
            queue.append(dict(role=row["role"], category=g["category"], first=a,
                              last=b, alone=alone,
                              review=f"https://www.twitch.tv/videos/{source['vod']}?t={max(0, second-3)}s"))
    queue.sort(key=lambda g: (-g["alone"], g["first"], g["role"]))
    return dict(source=source, live=len(live), complete=complete, missing=counts,
                simultaneous=Counter(map(len, missing.values())),
                extra_complete={k: sum(set(f.values()) <= kinds for f in missing.values())
                                for k, kinds in scenarios.items()},
                by_role={r["role"]: dict(raw=r["raw"], estimated=r["estimated"],
                         missing=Counter(f[r["role"]] for f in missing.values() if r["role"] in f),
                         alone=sum(list(f) == [r["role"]] for f in missing.values()))
                         for r in rows}, queue=queue)


if __name__ == "__main__":
    from .check_crossing_browser import sync_playwright, LAB
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, args=["--disable-gpu"])
        page = browser.new_page()
        page.goto((LAB / "peak-review.html").as_uri())
        args = page.evaluate("""() => [roleCoverageAudit.summary.map(
            ({role, raw, estimated, gaps}) => ({role, raw, estimated, gaps})),
            motion.live_samples, roleCoverageAudit.complete,
            {vod:data.vod, start:tr.start, fps:tr.fps}]""")
        browser.close()
    print(json.dumps(audit(*args), indent=2))
