"""Exercise corrections in an isolated browser. All manual assignments are synthetic."""
from pathlib import Path
import tempfile,json,sys
from .baseline import LAB,APP,save
from .contact_revision import project


def run():
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    log=json.loads((LAB/'match-log-rebuilt.json').read_text())
    url=(LAB/'player-log.html').as_uri()
    errors=[]
    with tempfile.TemporaryDirectory() as profile,sync_playwright() as pw:
        def launch():
            return pw.chromium.launch_persistent_context(profile,channel='chrome',headless=True,
                args=['--disable-gpu','--mute-audio'])
        def open_page(ctx):
            page=ctx.new_page()
            page.set_default_timeout(6000)
            page.on('pageerror',lambda exc:errors.append(str(exc)))
            page.goto(url,wait_until='domcontentloaded')
            assert page.locator('#revisionPanel').is_visible(),errors
            return page
        ctx=launch()
        page=open_page(ctx)
        other=open_page(ctx)
        try:
            def edit(p,collector,why):
                p.select_option('#exchangeType',value='camera')
                p.select_option('#exchangePick',index=p.evaluate('data.exchange_review.episodes.filter(r=>r.event!=null).findIndex(r=>r.event===2)'))
                p.locator('#exchangeButtons').get_by_text('Review contact').click()
                p.select_option('#verifyChoice',value='gain')
                p.select_option('#collector',value=str(collector))
                p.select_option('#challenger',value=str(challenger))
                p.select_option('#lastPlayer',value=str(previous))
                p.fill('#revisionReason',why)
                p.click('#keepDecision')
            def inspect(uid,count):
                page.select_option('#logPlayer',index=page.evaluate('uid=>data.player_log.players.findIndex(p=>p.uid===uid)',uid))
                assert page.locator('#logActions [data-change="2"]').count()==count
            def revision(n):
                page.wait_for_function("n=>el('revisionStatus').textContent.startsWith('Revision '+n+' · Saved')",arg=n)
            away=[p['uid'] for p in log['players'] if p['team']=='AWAY']
            a,b,challenger=away[1:4]
            previous=next(p['uid'] for p in log['players'] if p['team']=='HOME')
            edit(page,a,'')
            page.get_by_text('Enter what you saw',exact=False).wait_for()
            page.fill('#revisionReason','Synthetic contact for integration test')
            page.click('#keepDecision')
            revision(1)
            for uid in (a,challenger,previous):inspect(uid,1)
            edit(other,b,'Stale tab')
            other.get_by_text('Another tab changed',exact=False).wait_for()
            edit(page,b,'Replacement for test')
            revision(2)
            inspect(a,0)
            inspect(b,1)
            assert '1 confirmed wins' in page.locator('#verifiedTotals').inner_text()
            page.click('#undoContact')
            revision(3)
            inspect(a,1)
            inspect(b,0)
            page.click('#redoContact')
            revision(4)
            inspect(a,0)
            inspect(b,1)
            with page.expect_download() as downloaded:page.click('#exportControl')
            doc=json.loads(downloaded.value.path().read_text())
            view=project(log,doc['revisions'])
            assert view['totals']=={'gain':1}
            assert sum(p['counts']['collector'] for p in view['players'])==1
            assert sum(p['counts']['challenger'] for p in view['players'])==1
            import subprocess
            tmp=Path(profile)
            (tmp/'input.json').write_text(json.dumps(log),encoding='utf8')
            (tmp/'reviews.json').write_text(json.dumps(doc),encoding='utf8')
            cmd=[sys.executable,'-X','utf8','-m','siege_ai_v2.contact_revision',str(tmp/'input.json'),str(tmp/'reviews.json')]
            out=subprocess.check_output(cmd,encoding='utf8').strip()
            assert out==subprocess.check_output(cmd,encoding='utf8').strip()
            assert len(list(tmp.glob('reviewed-*.json')))==1
            assert json.loads(Path(out).read_text())['players']==view['players']
            ctx.close()
            ctx=launch()
            page=open_page(ctx)
            inspect(a,0)
            inspect(b,1)
            page.locator('#logActions [data-change="2"]').click()
            assert page.evaluate('index')==870
            assert page.locator('#revisionList p').count()==4
            page.locator('#revisionPanel summary').click()
            page.get_by_role('button',name='Reapply #1',exact=True).click()
            revision(5)
            inspect(b,0)
            inspect(a,1)
            assert not errors,errors
            result=dict(match_id=log['match_id'],synthetic=True,revision=view['revision'],
                changes=len(view['decisions']),stale_tab_rejected=True,restarted=True,frame=870)
            print(result)
            save(LAB/'contact-revision-check.json',result)
        finally:ctx.close()


if __name__=='__main__':run()
