"""Exercise the camera/radar evidence selector and check that identity stops at one sample."""
import sys
from .baseline import APP,LAB
sys.path.insert(0,str(APP/'target/ui-test-deps'))
from playwright.sync_api import sync_playwright


def run(worker):
    path=next((LAB/'star-integrated').glob('auto_1664581*/lineup.html')) if worker else LAB/'star-review.html'
    if '--weak' in sys.argv:path=LAB/'weak-review.html'
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page(viewport=dict(width=1360,height=980))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(path.as_uri())
        assert not errors,errors
        assert page.locator('#starPick').is_visible()
        page.locator('#starPick').select_option('0')
        assert page.locator('#detail').inner_text().startswith('Candidate · SB9 · RCM')
        result=page.evaluate("""()=>{
          const s=solo.selected
          if(s.analysis_eligible!==false||s.uid!==377647||data.players.length||data.tracking)throw Error('Isolation')
          if(el('lobbyProof').querySelector('a').href!==href(1434))throw Error('Wrong lobby')
          const orig=ctx.arc
          let rings=0
          ctx.arc=function(...args){if(args[2]===13)rings++;return orig.apply(ctx,args)}
          for(const [j,p] of s.sightings.entries()){
            el('starPick').value=String(j)
            rings=0
            el('starPick').onchange()
            if(index!==p.i||rings!==1||!solo.frames[index][0].some(q=>q[2]===p.key&&q[3]))throw Error('Observation '+j)
            if(el('source').href!==href(solo.start+p.i/6))throw Error('Source')
            el('soloMode').click()
            if(el('pitch').width!==960||index!==p.i)throw Error('Camera switch')
            el('soloMode').click()
            rings=0
            move(index+1)
            if(rings||el('detail').textContent.includes('SB9'))throw Error('Identity escaped')
          }
          ctx.arc=orig
          return s.sightings.length
        }""")
        assert not errors,errors
        print('Checked',result,'sightings')
        browser.close()


if __name__=='__main__':run('--worker' in sys.argv)
