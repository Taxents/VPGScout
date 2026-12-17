"""Verify shape, colour, source links and seeking on both independent reviews."""
from .baseline import APP,LAB,save
import sys
sys.path.insert(0,str(APP/'target/ui-test-deps'))
from playwright.sync_api import sync_playwright


def run():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page(viewport=dict(width=1360,height=980))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        result={}
        for name,side,at in [('villarreal',0,3700),('mindset',1,5483)]:
            page.goto((LAB/(name+'-review.html')).as_uri())
            assert not errors,errors
            assert not page.locator('#soloMode').is_visible()
            assert page.locator('#soloFill').is_visible()
            result[name]=page.evaluate("""([side,at])=>{
             if(!radarOnly||fallback||data.tracking||solo.analysis_eligible)throw Error('Isolation')
             if(!el('viewLegend').textContent.startsWith(side?'Blue triangles':'Blue discs'))throw Error('Legend')
             const arc=ctx.arc
             let seen=0,steps=0
             ctx.arc=function(...args){if(args[2]===7)seen++;return arc.apply(ctx,args)}
             for(let i=0;i<solo.frames.length;i+=7){
                seen=0;move(i)
                if(seen!==(unclassified.get(i)??(contrast?.frames??solo.frames)[i])[side].length)throw Error('Shape mismatch '+i)
                if(el('source').href!==href(solo.start+i/6))throw Error('Time mismatch')
                if(!el('readout').textContent.startsWith((unclassified.get(i)??solo.frames[i]).flat().filter(p=>p[3]).length+' detected'))throw Error('Counts')
                steps++
             }
             ctx.arc=arc
             move((at-solo.start)*6)
             return {steps,source:el('source').href,visible:solo.frames[index].flat().length}
            }""",[side,at])
            page.screenshot(path=str(LAB/(name+'-preview.png')))
            page.locator('#play').click()
            page.wait_for_function('timer!==0')
            page.wait_for_function('at=>index>(at-solo.start)*6+2',arg=at)
            page.locator('#play').click()
            assert not errors,errors
        print(result)
        save(LAB/'layout-browser.json',result)
        browser.close()


if __name__=='__main__':run()
