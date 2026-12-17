"""Exercise blinded review without saving any synthetic labels in scouting data."""
from .scouting_blind import build,agreement,DB
from .check_crossing_browser import sync_playwright
from pathlib import Path
import tempfile,json


def run():
    base=DB.parent
    folder,counts=build(base/"scouting-evidence",base/"scouting-blind")
    key=json.loads((folder/"key.json").read_bytes())
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
        reviews=[]
        for reviewer in ("test-a","test-b"):
            page=browser.new_page(viewport=dict(width=1320,height=900))
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto((folder/"index.html").as_uri())
            assert page.evaluate("""()=>data.tasks.every(t=>Object.keys(t).sort().join(',')==='code,kind,samples'&&t.samples.length===25&&t.samples.every(f=>f.length===23))""")
            page.fill("#reviewer",reviewer)
            for i in range(len(key["items"])):
                assert page.evaluate("()=>{draw(24);return frame===12&&$('response').hidden}")
                page.select_option("#before","yes" if i%2 else "unknown")
                page.click("#reveal")
                assert page.evaluate("()=>{stop();draw(24);return frame===24&&$('before').disabled}")
                if i%2:
                    page.select_option("#after","limited" if i==1 and reviewer=="test-b" else "effective")
                else:
                    assert page.is_disabled("#after")
                if i+1<len(key["items"]):
                    page.click("#next")
            page.click("#previous")
            assert page.is_disabled("#before")
            with page.expect_download() as downloaded:
                page.click("#export")
            output=Path(tmp)/reviewer
            downloaded.value.save_as(output)
            reviews.append(json.loads(output.read_bytes()))
            assert not errors,errors
            page.close()
        browser.close()
        result=agreement(key,reviews)
        assert result["counts"]["disputed"]==1 and not result["publication"]
        print(counts,result)


if __name__=="__main__":
    run()
