"""Regression test against an existing local screen. No database or video writes."""
import json,sys
from .baseline import LAB,APP
from .lineup_report import render
from .control_ledger import build,interruptions


def run():
    root=LAB/'anonymous-1656073'
    output=root/'lineup.html'
    detail=json.loads((root/'camera-control.json').read_text())
    ledger=json.loads((root/'lineup-control.json').read_text())
    data=json.JSONDecoder().raw_decode(output.read_text(encoding='utf8').split('const data=')[1])[0]
    assert data['match_id']==1656073 and not data['players'] and not data.get('tracking')
    assert build(data,detail)==ledger
    issues=interruptions(detail,ledger)
    assert [i for i,v in issues.items() if v['kind']=='jump']==[5,7]
    assert [v['last']-v['first']-1 for v in issues.values() if v['kind']=='missing']==[4,6,3,3]
    render(data,output,detail)
    assert data['control']==ledger
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(output.as_uri(),wait_until='domcontentloaded')
        page.set_default_timeout(7000)
        assert not errors,errors
        assert 'Anonymous camera review' in page.inner_text('#context')
        assert page.is_hidden('#playerLog') and page.is_visible('#ballReview') and page.is_visible('#exchangeReview')
        assert page.inner_text('#playbackTitle')=='Broadcast coordinates'
        assert page.evaluate("""cameraBlend([0,2],[4,6],.5,6,false).join()==='2,4' &&
            cameraBlend([0,2],[4,6],.5,6,true)[0]===0 &&
            cameraBlend([0,2],[104,6],.5,6,false)[0]===0 &&
            cameraBlend(null,[4,6],.5,6,false)===null""")
        page.select_option('#controlFilter',value='')
        assert page.locator('.inspectBreak').count()==6
        page.locator('#exchange-1 .inspectBreak').click()
        page.wait_for_function('()=>index===1280&&!timer')
        assert '2955082351' in page.locator('#source').get_attribute('href')
        page.uncheck('#cameraSmooth')
        page.evaluate('move(1269)')
        assert page.inner_text('#readout').startswith('Camera ball')
        assert not errors,errors
        browser.close()
    print('Anonymous replay passed. Four gaps, two jumps, original control ledger unchanged.')


if __name__=='__main__':run()
