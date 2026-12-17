"""Cross-client playback contract at every tick and quarter tick in reverse."""
import json,sys
from pathlib import Path
from .check_crossing_browser import sync_playwright


def verify(folder):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
        names=("noir","mindset","villarreal") if (folder/"mindset").exists() or (folder/"villarreal").exists() else ("siege","noir")
        for name in names:
            errors=[]
            page=browser.new_page(viewport={"width":1360,"height":920})
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto((folder/name/"index.html").resolve().as_uri())
            if name=="siege":
                page.locator("#mode").select_option(index=1)
                page.get_by_role("button",name="Collection · 3899",exact=True).click()
                assert page.evaluate("t")==3899
                assert "2026" in page.locator("#note").inner_text()
            page.screenshot(path=str(folder/(name+".png")))
            if page.evaluate("Boolean(data.dual?.peer_ball_ticks)"):
                sample=page.evaluate("""()=>{
                    let best=-1, count=-1
                    for (const [t,f] of data.frames.entries()){
                      if(!f.other_view?.ball)continue
                      const pts=[...f.team,...f.other]
                      if(pts.some(p=>![1,3,4].includes(p[3])))continue
                      const votes=pts.filter(p=>p[3]===3).length
                      if(votes>count){count=votes;best=t}
                    }
                    if(best>=0)draw(best)
                    return best
                }""")
                if sample>=0:
                    assert "Ball from second" in page.locator("#details").inner_text()
                    page.screenshot(path=str(folder/f"{name}-dual-{sample}.png"))
            page.evaluate("""()=>{
              if (!data.continuous) return
              const tRef=data.frames.findIndex(f=>f.live && f.ball?.[2]===7 && f.team.some(p=>p[3]===7))
              if(tRef<0) return
              draw(tRef)
              if(!$('details').textContent.includes('reference only'))throw Error('Missing reference warning')
              $('hideRefs').click()
              if($('details').textContent.includes('reference only'))throw Error('Visible reference')
              $('hideRefs').click()
              $('raw').click()
              if(/interpolated|interpolation|forecast|reference only/.test($('details').textContent))
                throw Error('Inferred point in source view')
              $('raw').click()
            }""")
            result=page.evaluate("""()=>{
              let h=2166136261
              const feed=n=>{h=Math.imul(h^n,16777619)>>>0}
              const pos=x=>feed(Math.floor(x*1000+.500001))
              for(let j=4*(data.frames.length-1);j>=0;j--){
                const f=sample(j/4)
                feed(j);pos(data.start+j/24);feed(f.live);feed(f.cut)
                for(const k of ['team','other']){
                  feed(f[k].length)
                  for(const [id,x,y,s,seg] of f[k]){
                    feed(id);pos(x);pos(y);feed(s);feed(seg)
                  }
                }
                feed(f.ball?.[2]||0)
                if(f.ball){pos(f.ball[0]);pos(f.ball[1])}
                for(const c of f.control)feed(c.charCodeAt(0))
              }
              for(const e of data.episodes){
                draw(e.first);draw(e.last)
                if(!$('source').href.endsWith('?t='+Math.floor(data.start+e.last/6-3)+'s'))throw Error('time')
              }
              return [h,data.episodes.length+(data.issues?.length||0)+data.queue.length]
            }""")
            if errors:
                raise RuntimeError(errors)
            print(name,result)
            (folder/name/"browser-check.json").write_text(json.dumps(result))
            page.close()
        browser.close()


if __name__=="__main__":
    verify(Path(sys.argv[1]))
