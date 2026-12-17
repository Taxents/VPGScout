"""Audit an arbitrary completed public intake through its serialized history and UI."""
from contextlib import closing
import json
import sys
from .scouting_audit import DB,reader
from .scouting_refresh import fresh,digest
from .scouting_intake import register,location,load,check
from .check_crossing_browser import sync_playwright


def verify(mid,db=DB):
    report=db.parent/"scouting-evidence"/str(mid)
    record=json.loads((report/"refresh.json").read_bytes())
    assert record["fixture"]==mid and fresh(report,record["key"])
    archive=report/"history"/record["key"]
    assert fresh(archive,record["key"])
    source,=[p for p in (db.parent/"scouting-intake").glob("*/active.txt")
             if p.read_text()==record["revision"]]
    root=source.parent
    revision=root/record["revision"]
    assert digest(revision/"timeline.json")==record["revision"]
    data=json.loads((revision/"timeline.json").read_bytes())
    assert data["id"]==mid and data["analysis_eligible"] is False
    screen=data["source_screen"]
    spec=register(db,mid,data["vod"],data["start"],screen["duration"],screen["tags"])
    assert location(db,spec)==root
    raw,live,*_=load(spec,root)
    assert raw==screen
    check(spec,raw["coverage"],len(data["frames"]))
    assert all(not ok or f["live"] for ok,f in zip(live,data["frames"],strict=True))
    stats=json.loads((revision/"evaluation.json").read_bytes())
    assert stats["final"]["complete"]==stats["coverage"]["all_supported"]
    for file,expected in data["scouting_provenance"]["camera_blocks"].items():
        assert digest(root/"measurements"/file)==expected
    with closing(reader(db.parent/"scouting-jobs.sqlite")) as c:
        assert c.execute("SELECT COUNT(*) FROM stages WHERE revision=? AND status='complete'",
                         (record["revision"],)).fetchone()[0]==4
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
        page=browser.new_page()
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.goto((archive/"index.html").as_uri())
        result=page.evaluate("""()=>{
          if(data.players.length!==22||data.actions.publication!==false||data.nameplates.publication!==false)
            throw Error('roster or publication')
          if(data.scoreboard.length!==m.home_score+m.away_score)throw Error('wrong score')
          for(const p of data.players){
            $('roster').value=String(p.uid);profile()
            if(!$('source').textContent.includes(String(p.uid)))throw Error('wrong profile')
          }
          let checks=0,poses=0
          F.forEach((f,i)=>{
            draw(i)
            if(!f.live)return
            if(camera(i))poses++
            for(let s=0;s<5;s++){
              const g=sample(Math.min(end,i+s/5))
              if(g.team.length!==11||g.other.length!==11||!g.ball)throw Error('missing display tick')
              checks++
            }
          })
          return {checks,poses,revision:data.revision,complete:quality.complete,
             lobby:Object.keys(data.lobby).length,spells:data.actions.spells.length,
             context:data.actions.context.cases.length,nameplates:data.nameplates.intervals.length,
             controller:data.nameplates.controller_leads.length}
        }""")
        assert result["checks"]==5*stats["final"]["live"] and result["poses"]>0
        assert result["revision"]==record["revision"] and result["complete"]==stats["final"]["complete"]
        assert not errors,errors
        print(mid,result)
        browser.close()


if __name__=="__main__":
    verify(int(sys.argv[1]))
