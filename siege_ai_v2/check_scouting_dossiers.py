"""Local Chrome regression with a temporary browser profile."""
from pathlib import Path
from argparse import ArgumentParser
from .scouting_audit import DB
from .check_crossing_browser import sync_playwright


def run(root=DB.parent):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu"])
        page=browser.new_page(viewport=dict(width=1390,height=920))
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        uri=(root.resolve()/"scouting-dossiers/index.html").as_uri()
        page.goto(uri+"#p859189/CDM")
        assert not errors,errors
        print(page.inner_text("#stamp"))
        assert "ttttax" in page.inner_text("#left")
        assert page.input_value("#left select")=="CDM"
        assert "11 of 13 with action data" in page.inner_text("#left")
        assert "16.18" in page.inner_text("#left")
        assert "2 grade only" in page.inner_text("#left")
        assert "Back towards own goal" in page.inner_text("#left")
        if page.locator("#left .rolePanel").count():
            check_player(page,uri)
        page.fill("#search","378892")
        page.click("#second")
        assert "TreRobertsxn" in page.inner_text("#right")
        page.fill("#right textarea","Test evidence")
        page.click("#right button.save")
        page.reload()
        page.click("#open")
        assert page.input_value("#right textarea")=="Test evidence"
        page.locator("#right summary").first.click()
        page.wait_for_selector("#right .fixture")
        assert page.locator("#right a").count()>=3
        assert page.locator("#right button.save").is_enabled()
        page.fill("#search","ttttax")
        page.select_option("#roleFilter","CDM")
        page.select_option("#minimum","10")
        page.select_option("#pattern","Forward under pressure")
        assert page.locator(".result").count()==1
        page.locator(".result button").first.click()
        assert "Forward under pressure" in page.locator("#left a.selectedPlay").first.inner_text()
        assert "Short name" in page.locator("#left a.selectedPlay").first.inner_text()
        page.locator("#left a.selectedPlay").first.click()
        page.wait_for_load_state("load")
        assert "/history/" in page.url and "#u859189/m" in page.url
        assert page.inner_text("#scene")=="Forward under pressure",(page.url,page.inner_text("#scene"),errors)
        assert "62:42" in page.inner_text("#momentClock")
        page.click("#recruit")
        page.wait_for_load_state("load")
        assert "Recruitment" in page.title()
        page.click("#clubs")
        page.fill("#search","Siege")
        page.press("#search","Enter")
        assert page.inner_text("#left h2")=="Siege"
        page.get_by_text("Find players from this team",exact=True).click()
        page.locator("#left .roster button").filter(has_text="ttttax").click()
        assert page.inner_text("#left h2")=="ttttax"
        page.click("#reset")
        page.click("#people")
        page.select_option("#video","repeat")
        page.select_option("#roleFilter","CM")
        page.select_option("#pattern","Forward under pressure")
        assert page.locator('#matches [data-key="p395120"]').count()==1
        assert page.locator('#matches [data-key="p859189"]').count()==0
        page.locator('#matches [data-key="p395120"] button').first.click()
        assert "in 2 matches" in page.inner_text("#left .repeat")
        assert page.locator("#left a.selectedPlay").count()>=2
        assert "distinct actions" in page.inner_text("#left .videoSample")
        page.click("#reset")
        page.fill("#search","859189")
        page.select_option("#roleFilter","CM")
        page.select_option("#minimum","10")
        assert page.locator("#matches .result").count()==0
        page.click("#reset")
        page.select_option("#roleFilter","ST")
        page.select_option("#minimum","5")
        page.select_option("#sort","3")
        assert page.locator("#matches .result").count()>10
        assert "goals" in page.locator("#matches .result").first.inner_text()
        for w in (1366,1180,800,390):
            page.set_viewport_size(dict(width=w,height=880))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),w
        assert not errors,errors
        print("Comparison, shortlist, tactical filters, team roster, archived evidence and return link passed")
        browser.close()


def check_situations(page):
    """Match the role search, grouped clips and comparison to the same sample."""
    page.click("#reset")
    page.select_option("#roleFilter","WM")
    page.select_option("#pattern","?Starting width")
    page.select_option("#response","repeated")
    assert page.is_hidden("#video") and page.is_visible("#response")
    result=page.locator('#matches [data-key="p52812"]')
    assert "4 of 4 measured matches" in result.inner_text()
    assert "31 of 113 examples" in result.inner_text()
    result.locator("button").first.click()
    assert "31 of 113 in an outside lane" in page.inner_text("#left .questions")
    assert "Text at 1 of 113" in page.inner_text("#left .questions")
    page.locator('#matches [data-key="p712851"] button').last.click()
    assert page.locator("#sharedVideo details").first.evaluate("n=>n.open")
    assert "34 of 68 in an outside lane" in page.inner_text("#sharedVideo")
    scope="#sharedVideo select[aria-label='Video comparison sample']"
    for mode in ("opponent","fixture"):
        page.select_option(scope,mode)
        text=page.inner_text("#sharedVideo")
        assert "27 of 94" in text and "23 of 46" in text
        assert text.count("3 contributing matches")==2
    page.select_option(scope,"text")
    text=page.inner_text("#sharedVideo")
    assert "1 of 113 opportunities included" in text and "2 of 68 opportunities included" in text
    page.select_option(scope,"all")
    page.locator("#sharedVideo .pairedRates summary").first.click()
    link=page.locator("#sharedVideo .evidencePicks a").first.get_attribute("href")
    assert "/history/" in link and "#match/m" in link and link.endswith("/p52812")
    for w in (390,800,1180,1390):
        page.set_viewport_size(dict(width=w,height=880))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),w
    page.select_option("#roleFilter","CDM")
    assert page.input_value("#pattern")=="" and page.is_visible("#video")
    page.select_option("#pattern","?Playing out of pressure")
    page.fill("#search","859189")
    page.select_option("#response","repeated")
    assert page.locator("#matches .result").count()==0
    page.select_option("#response","different")
    assert page.locator("#matches .result").count()==0
    for response in ("observed","unclear"):
        page.select_option("#response",response)
        assert page.locator("#matches .result").count()==1
        assert "3 of 3 examples" in page.inner_text("#matches") and "1 unmeasured" in page.inner_text("#matches")
    page.click("#clubs")
    assert page.is_hidden("#response") and page.input_value("#pattern")==""
    page.click("#reset")
    print("Repeated role questions, match counts, missing outcomes and shared video comparisons passed")


def check_player(page,uri):
    """Verify role cohorts, evidence boundaries and the actual replay frame."""
    page.set_default_timeout(6500)
    assert "20" in page.inner_text("#left .scoutHeader")
    assert "2 grade-only matches" in page.inner_text("#left .scoutHeader")
    assert page.input_value("#left .rolePanel > .bar select")=="passes"
    assert "CDM index 54.7" in page.inner_text("#left .roleIndex summary")
    assert "Fewer tackles per report" in page.inner_text("#left .activityTags")
    page.click("#left .activityTags button[data-metric=tackles]")
    assert page.input_value("#left .rolePanel > .bar select")=="tackles"
    assert "P4–P11" in page.inner_text("#left .rolePanel")
    page.select_option("#left .rolePanel > .bar select","passes")
    assert "P69" in page.inner_text("#left .peerBand") and "42 other" in page.inner_text("#left .peerBand")
    assert "16 of 130" in page.inner_text("#left .involvement")
    trend=page.inner_text("#left .trendLine")
    assert "17.6" in trend and "14.2" in trend
    page.locator("#left .formChart button").first.click()
    assert page.locator("#left .formChart button").first.get_attribute("aria-pressed")=="true"
    page.click("#left .roleSplits summary")
    page.select_option("#left .roleSplits select","Opponent")
    assert sum(map(int,page.locator("#left .roleSplits td:last-child").all_inner_texts()))==11
    page.select_option("#left .rolePanel > .bar select","grade")
    for w in (390,800,1180,1390):
        page.set_viewport_size(dict(width=w,height=880))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),w
    assert page.locator("#left .formChart button").count()==12
    assert "Direct text at 0 of 20" in page.inner_text("#left .playerVideo")
    assert "5 teammate" in page.inner_text("#left .outcomePanel")
    assert "0 opponent" in page.inner_text("#left .outcomePanel")
    assert "11 unclear" in page.inner_text("#left .outcomePanel")
    page.click("#left [data-group=role]")
    assert "Central protection" in page.inner_text("#left .questions")
    page.click("#left [data-group=positions]")
    assert "115" in page.inner_text("#left .observationTabs")
    assert "White trail" in page.inner_text("#left .positionMap")
    assert page.locator("#left .positionMap svg polyline").count()==2
    assert "8.5 m forward" in page.inner_text("#left .posFocus")
    page.click("#left .posFocus a")
    page.wait_for_load_state("load")
    assert "/history/" in page.url and "#match/m4/p859189" in page.url
    assert page.inner_text("#scene")=="Off-ball position"
    assert page.evaluate("t")==267 and "ttttax" in page.inner_text("#proof")
    assert page.is_visible("#refocus")
    assert page.get_attribute("#recruit","href").endswith("#p859189/CDM")
    evidence=page.url.split("#")[0]
    page.goto(evidence+"#u859189/m457")
    page.wait_for_function("document.getElementById('scene').innerText==='Possible intervening touch'")
    page.locator("#steps button").filter(has_text="Possible touch").first.click()
    assert page.evaluate("t")==5241
    page.goto(evidence+"#u859189/m365")
    page.wait_for_function("document.getElementById('scene').innerText==='Forward under pressure'")
    assert "0.83 s before" in page.inner_text("#proof")
    assert "marker learned from a short name" in page.inner_text("#proof")
    page.locator("#steps button").filter(has_text="Identity cue").first.click()
    assert page.evaluate("t")==4149
    page.goto(uri+"#p859189/CDM|p855527/CDM")
    assert "6 shared opponents" in page.inner_text("#commonContext")
    page.click("#commonContext > div:last-child > details > summary")
    assert page.locator("#commonContext table tr").count()==7
    for w in (390,800,1180,1390):
        page.set_viewport_size(dict(width=w,height=880))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),w
    page.select_option("#commonContext select[aria-label='Match context']","fixture")
    page.select_option("#commonContext select[aria-label='Compare reported metric']","grade")
    page.select_option("#roleFilter","CDM")
    page.select_option("#minimum","10")
    page.fill("#search","859189")
    page.select_option("#sort","0")
    assert "P69" in page.inner_text("#matches") and "11 reports" in page.inner_text("#matches")
    page.select_option("#band","upper")
    assert page.locator("#matches .result").count()==0
    page.select_option("#sort","1")
    page.select_option("#band","keep-lower")
    assert page.locator("#matches .result").count()==1
    page.select_option("#band","keep-upper")
    assert page.locator("#matches .result").count()==0
    page.select_option("#sort","0")
    page.select_option("#band","rank")
    page.select_option("#video","text")
    assert page.locator("#matches .result").count()==0
    page.select_option("#video","contact")
    assert page.locator("#matches .result").count()==1
    page.click("#clubs")
    assert page.input_value("#video")==""
    page.click("#reset")
    page.fill("#search","377647")
    result=page.locator('#matches [data-key="p377647"] button').first
    assert "SB9 · CM" in result.inner_text()
    result.click()
    assert "7 action reports" in result.inner_text()
    activity=page.evaluate("""() => data.players.filter(r=>r[0]===377647&&r[4]==='CM')
        .reduce((n,r)=>n+(data.videos[r[2]]?.players['377647']?.sample?.observed||0),0)""")
    assert str(activity)+" actions" in result.inner_text()
    assert page.locator("#left .scoutHeader strong").nth(2).inner_text()==str(activity)
    if page.evaluate("!!data.videos['1657983']"):
        page.goto(uri+"#p957057/FB")
        page.wait_for_function("document.querySelector('#left h2').textContent==='neegy'")
        scores=page.locator('#left .scoreLinks[data-fixture="1657983"]')
        scores.evaluate("el=>{for(let node=el.parentElement;node;node=node.parentElement)if(node.tagName==='DETAILS')node.open=true}")
        scores.locator("summary").click()
        assert scores.locator("a.sourceOnly").is_visible()
        assert "2 of 3" in scores.locator("summary").inner_text()
        assert scores.locator("a.sourceOnly").get_attribute("href")=="https://www.twitch.tv/videos/2953177328?t=2162s"
        assert scores.locator("a[href*='#match/m']").count()==2
        assert page.evaluate("""() => Object.values(data.videos).every(v=>{
            const f=data.fixtures[v.fixture], scores=f.scoreChanges
            return scores?.length===f.score[0]+f.score[1]&&scores.every(c=>c.moment==null||c.moment<v.moments)
        })""")
        page.select_option("#left .playerVideo > select:first-of-type","1657983")
        page.locator("#left .flightLink[href*='#match/m12']").click()
        page.wait_for_load_state("load")
        assert "/1657983/history/" in page.url and page.inner_text("#scene")=="Control after a flight"
        page.locator("#steps button").filter(has_text="High point").first.click()
        assert page.evaluate("t")==473
        assert "5.5 m" in page.inner_text("#stepNote")
        page.goto(uri+"#p859189/CDM")
        print("Primary role totals and the WENELIZE aerial replay passed")
        if page.evaluate("!!data.videos['1664572']"):
            check_situations(page)
    page.goto(uri+"#p99999999999")
    page.wait_for_function("document.getElementById('left').textContent.includes('unavailable in this snapshot')")
    assert not page.locator("#left h2").count()
    page.goto(uri+"#p859189/CB")
    page.wait_for_function("document.querySelector('#left select')?.value==='CB'")
    assert "No match video" in page.inner_text("#left")
    assert not page.locator("#left .playerVideo").count()
    page.goto(uri+"#p859189/CDM")
    page.reload()
    print("Field counts, role comparison, sample bounds, held-back turn, cue timing and position links passed")


if __name__=="__main__":
    ap=ArgumentParser()
    ap.add_argument("data",type=Path,nargs="?",default=DB.parent)
    run(ap.parse_args().data)
