"""Exercise the standalone review, including every saved passage."""
import sys
from pathlib import Path
from .check_crossing_browser import sync_playwright


def verify(folder):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, args=["--disable-gpu"])
        page = browser.new_page(viewport={"width":1360,"height":920})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto((folder/"index.html").resolve().as_uri())
        assert "RCB" in page.locator("#note").inner_text()
        page.locator("#show").uncheck()
        page.locator("#show").check()
        page.locator("#mode").select_option(index=1)
        note = page.locator("#note").inner_text()
        assert "3899" in note and "3900" in note and "1047" in note, note
        print(note)
        page.locator("#next").click()
        page.locator("#prev").click()
        counts = page.evaluate("""()=>{
          function walk(){
            for(let i=0;i<list.length;i++){
              $('passage').selectedIndex=i;jump()
              if(t!==Math.max(0,list[i].first-6))throw Error('seek')
              if(!$('source').href.endsWith('?t='+Math.floor(data.start+t/6-3)+'s'))throw Error('url')
              draw(list[i].last)
              if(/undefined|NaN/.test($('note').textContent))throw Error($('note').textContent)
            }
            return list.length
          }
          const e=walk()
          $('mode').selectedIndex=0
          let n=0
          for(const role of Object.values(data.roles)){
            $('role').value=role;update();n+=walk()
          }
          return [e,n]
        }""")
        assert counts == [52,504] and not errors, (counts,errors)
        print(counts)
        browser.close()


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
