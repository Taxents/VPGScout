"""Test anonymous-to-reviewed links with temporary synthetic identities and votes."""
import json
from pathlib import Path
import tempfile
from contextlib import closing
from .scouting_audit import DB,TRIALS,reader
from .scouting_consensus import checked_key,observe
from .scouting_annotations import publish_review
from .check_crossing_browser import sync_playwright


def run():
    base=DB.parent/"scouting-blind"
    key=checked_key(base/(base/"active.txt").read_text())
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
        manifests=[*TRIALS.glob("*/manifest.json"),
                   *(DB.parent/"scouting-intake").glob("*/*/manifest.json"),
                   *(DB.parent/"scouting-imports/revisions").glob("*/manifest.json")]
        sources={json.loads(path.read_bytes())["revision"]:path for path in manifests}
        for mid,revision in sorted({(x["fixture"],x["revision"]) for x in key["items"].values()}):
            src=sources[revision]
            assert json.loads(src.read_bytes())["fixture"]==mid
            page=browser.new_page()
            errors=[]
            page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto((DB.parent/"scouting-evidence"/str(mid)/"index.html").as_uri())
            assert page.evaluate("()=>data.revision")==revision
            assert page.locator("#roster option").count()==22
            if page.locator("#crossingCase option").count():
                page.evaluate("()=>{$('reviewCrossing').click();pause();if(t!==selectedAction.start)throw Error('wrong crossing')}")
            supported=page.evaluate("()=>data.actions.context.cases.filter(c=>c.reviewable)")
            cases=[(code,r) for code,r in key["items"].items() if r["fixture"]==mid and
                   any(all(c[k]==r[k] for k in ("kind","start","slot")) for c in supported)]
            print(mid,len(cases),"direct identity windows in blind set")
            code,r=cases[0]
            page.locator("#reviewBox summary").click()
            page.select_option("#interval",f"movement-{r['start']-12}-{r['slot']}")
            assert page.is_disabled("#saveOutcome")
            page.select_option("#mintClub",index=1)
            page.fill("#mappingProof","Synthetic sides for UI test")
            page.fill("#reviewer","Test operator")
            page.fill("#justification","Synthetic identity")
            page.select_option("#actor",index=1)
            uid=int(page.input_value("#actor"))
            page.click("#saveReview")
            with page.expect_download() as downloaded:
                page.click("#exportReview")
            record=json.loads(downloaded.value.path().read_bytes())
            target=Path(tmp)/f"{mid}.sqlite"
            publish_review(DB,src.parent,record,target)
            reviews=[dict(batch=key["batch"],rubric=key["rubric"],reviewer=name,
                     votes={code:dict(before="yes",after="limited")}) for name in ("test1","test2")]
            with closing(reader(target)) as c:
                result=observe(key,reviews,[c])
                assert len(result["cases"])==1 and result["cases"][0]["uid"]==uid
                assert not result["publication"]
            assert not errors,errors
            page.close()
        browser.close()


if __name__=="__main__":
    run()
