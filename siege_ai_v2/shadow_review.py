"""Build a standalone evidence review from the frozen Siege viewer and detector archive."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
from .shadow_siege import audit, LAB, np, distance
from .check_crossing_browser import sync_playwright


def rendered(browser):
    page = browser.new_page()
    page.goto((LAB/"peak-review.html").as_uri())
    return page.evaluate("""()=>{
      el('smooth').checked=true
      const live=new Set(motion.live_samples)
      const roles=Object.fromEntries(slots.filter(s=>s.symbol>0).map(s=>[s.symbol,s.role]))
      const frames=tr.frames.map((raw,t)=>{
        const f=interpolated(t,0)
        const team=f.team.map(([k,x,y])=>[k,x,y,roleCoverageAudit.summary.find(r=>r.k===k).samples[t]])
        const other=f.other.map(([x,y,id])=>[id,x,y,raw.other.some(r=>r[2]===id)?1:2])
        const ball=f.ball?[...f.ball.slice(0,2),raw.ball&&!motion.ball_conflicts?.[t]?1:2]:null
        return {live:live.has(t),cut:breaks.has(t),team,other,ball}
      })
      return {id:data.match_id,key:data.track_key,roles,frames,start:tr.start,fps:tr.fps,vod:data.vod,
        episodes:data.exchange_review.episodes.map(({first,last,team,previous_team,second_contact,status,context,reason,source})=>
        ({first,last,team,previous_team,second_contact,status,context,reason,source,
          approaches:data.exchange_review.approaches.filter(a=>a.last===first&&a.collection?.samples?.[0]===last)
            .map(({track_id,kind,collection})=>({track_id,kind,collection}))}))}
    }""")


def chains(frames, peaks, symbol, shift=0):
    """Only unambiguous consecutive readings. Never infer a missing point."""
    run = []
    for t, f in enumerate(frames):
        u = t + shift
        free = []
        if f["live"] and 0 <= u < len(peaks):
            for x,y,q,total,label,_,other in peaks[u,symbol-4].tolist():
                if q < 135 or label != symbol or total < other:
                    continue
                if any(k != symbol and distance((x,y),(a,b)) < 1.7 for k,a,b,_ in f["team"]):
                    continue
                free.append([t,x,y,q])
        if (f["cut"] or len(free) != 1 or
                run and distance(run[-1][1:],free[0][1:]) > 2.05):
            if len(run) >= 3:
                yield run
            run = []
        if len(free) == 1:
            run.append(free[0])
    if len(run) >= 3:
        yield run


def build():
    report = audit()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
        data = rendered(browser)
        browser.close()
    if data["key"] != report["viewer_key"]:
        raise ValueError("Viewer changed during review")
    data.update(analysis_eligible=False, schema=1, peaks_key=report["peaks_key"])
    frames = data["frames"]
    with np.load(LAB/"colour-peaks.npz") as pack:
        peaks = pack["values"]
    stats = {}
    for shift in (0,-9,9):
        counts = Counter()
        for key, role in data["roles"].items():
            k = int(key)
            for run in chains(frames,peaks,k,shift):
                for t,x,y,q in run:
                    f = frames[t]
                    marker = next((p for p in f["team"] if p[0]==k),None)
                    if marker is None:
                        counts["absent"] += 1
                        if not shift:
                            f.setdefault("candidates",[]).append([k,x,y,q])
                    elif marker[3]==1:
                        counts["raw"] += 1
                        counts["near"] += distance((x,y),marker[1:]) <= 1.6
        stats[shift] = counts
    report["timing"] = stats
    for g in report["queue"]:
        k = next(int(k) for k,v in data["roles"].items() if v==g["role"])
        g["repeated"] = sum(any(p[0]==k for p in frames[t].get("candidates",[]))
                            for t in range(g["first"],g["last"]+1))
    if sum(g["repeated"] for g in report["queue"]) != stats[0]["absent"]:
        raise ValueError("Gap accounting mismatch")
    data["queue"] = report["queue"]
    folder = LAB/datetime.now(timezone.utc).strftime("review-%Y%m%dT%H%M%S%fZ")
    folder.mkdir()
    (folder/"audit.json").write_text(json.dumps(report,indent=2))
    payload = json.dumps(data,separators=(",",":")).replace("<","\\u003c")
    (folder/"timeline.json").write_text(payload)
    html = Path(__file__).with_name("shadow_review.html").read_text(encoding="utf8")
    (folder/"index.html").write_text(html.replace("__DATA__", payload),encoding="utf8")
    print(folder,stats)
    return folder


if __name__ == "__main__":
    build()
