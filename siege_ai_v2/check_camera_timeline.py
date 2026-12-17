"""Run the camera-only standalone review against the original ACG and DP screen."""
import json,sys
from .baseline import LAB,APP
from .lineup_report import render


def run():
    root=LAB/'gpu-sequence'
    detail=json.loads((root/'camera-control.json').read_text())
    data=json.JSONDecoder().raw_decode((root/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    assert not data.get('tracking') and data['match_id']==1653934
    from .control_ledger import build
    prior=data['control']
    expected=build(data,detail)
    before=expected['control_key']
    for group,extra in [('spans',{'elapsed_s','next_control'}),('events',{'control_samples','next_control'})]:
        for old,new in zip(prior[group],expected[group],strict=True):
            assert all(old.get(k)==new.get(k) for k in (old.keys()|new.keys())-extra)
    output=LAB/'camera-travel.html'
    render(data,output,detail)
    assert data['control']['control_key']==before
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(output.as_uri(),wait_until='domcontentloaded')
        page.set_default_timeout(6500)
        assert not errors,errors
        assert page.locator('#ballReview').is_visible()
        assert page.locator('#playbackTitle').inner_text()=='Broadcast coordinates'
        assert page.locator('#exchangeReview').is_visible()
        page.select_option('#exchangeType',value='new')
        page.locator('#exchangeButtons button').last.click()
        assert page.evaluate('index===data.exchange_review.episodes.find(r=>r.source==="adjacent"&&!r.overlaps.length).last')
        page.select_option('#exchangePick',index=page.evaluate("""data.exchange_review.episodes.filter(
            r=>r.source==='adjacent'&&!r.overlaps.length).findIndex(r=>r.first===4864)"""))
        assert 'Opponent nearby before' in page.locator('#exchangeReason').inner_text()
        page.locator('#exchangeTimes button').first.click()
        assert page.evaluate('index')==4867
        page.evaluate('move(3169)')
        assert 'Estimated 509, 358 px' in page.locator('#readout').inner_text()
        page.uncheck('#cameraSmooth')
        assert 'Camera ball · 418, 330 px' in page.locator('#readout').inner_text()
        page.check('#cameraSmooth')
        page.evaluate('move(0)')
        page.select_option('#ballFilter',value='travel')
        for i in [185,2119,3152]:
            page.locator('#ballForward').click()
            assert page.evaluate('index')==i
            assert 'Exact touches unconfirmed' in page.locator('#ballNote').inner_text()
        page.evaluate('move(3156)')
        page.locator('#pitch').screenshot(path=str(LAB/'camera-travel.png'))
        page.locator('#ballReplay').click()
        page.wait_for_function('()=>!timer')
        assert page.evaluate('index')==3168
        page.locator('#back').click()
        assert page.evaluate('index')==3138
        page.select_option('#ballFilter',value='unseen')
        page.locator('#ballForward').click()
        assert page.locator('#readout').inner_text()=='No inferred location'
        page.select_option('#exchangeType',value='camera')
        page.locator('#exchangeButtons').get_by_text('Review contact').click()
        page.select_option('#verifyChoice',value='gain')
        page.select_option('#collector',index=1)
        page.fill('#revisionReason','Synthetic import and restore check')
        page.click('#keepDecision')
        page.wait_for_function("()=>el('revisionStatus').textContent.startsWith('Revision 1 · Saved')")
        with page.expect_download() as downloaded:page.click('#exportControl')
        review=json.loads(downloaded.value.path().read_text())
        from .contact_revision import import_review
        contacts=json.loads((LAB/'camera-travel-contacts.json').read_text())
        result=import_review(contacts,review)
        assert result['totals']=={'gain':1}
        assert sum(len(t['gained']) for t in result['teams'].values())==1
        assert sum(len(t['lost']) for t in result['teams'].values())==1
        assert sum(p['counts']['collector'] for p in result['players'])==1
        page.click('#undoContact')
        page.wait_for_function("()=>el('revisionStatus').textContent.startsWith('Revision 2 · Saved')")
        assert '0 of 19 reviewed' in page.locator('#verifiedTotals').inner_text()
        assert not errors,errors
        browser.close()
    print('Camera-only review passed',before)


if __name__=='__main__':run()
