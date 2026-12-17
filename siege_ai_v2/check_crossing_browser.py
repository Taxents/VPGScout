"""Exercise every preview and raw comparison in the three source reports."""
import sys
from .baseline import APP,LAB,save
sys.path.insert(0,str(APP/'target/ui-test-deps'))
from playwright.sync_api import sync_playwright


def run():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page(viewport=dict(width=1360,height=980))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        result={}
        for name in ['villarreal','mindset','noir']:
            page.goto((LAB/('crossing-'+name+'.html')).as_uri())
            assert not errors,errors
            page.locator('#crossingCount').click()
            result[name]=page.evaluate("""()=>{
             const original=JSON.stringify(solo.frames)
             const pick=el('crossingPick')
             if(solo.analysis_eligible||soloFocus?.crossing)throw Error('Isolation')
             let rings=0,dashed=0,steps=0,added=0
             const arc=ctx.arc
             ctx.arc=function(...args){
               if(args[2]===14)rings++
               if(args[2]===10)dashed++
               return arc.apply(ctx,args)
             }
             for(const [j,event] of solo.crossings.entries()){
               pick.value=String(j);pick.onchange()
               if(index!==event.first)throw Error('Seek')
               for(let i=event.first;i<=event.last;i++){
                 const extra=event.links.filter(l=>l.end<i&&i<l.start).length
                 const expected=solo.frames[i].flat().filter(p=>!p[3]).length+extra
                 rings=dashed=0;move(i)
                 if(rings!==2||dashed!==expected)throw Error('Preview '+i+' '+rings+' '+dashed+' '+expected)
                 if(el('source').href!==href(solo.start+i/6))throw Error('Source')
                 rings=dashed=0;el('soloFill').click()
                 if(rings||dashed)throw Error('Raw')
                 el('soloFill').click()
                 steps++;added+=extra
               }
             }
             ctx.arc=arc
             pick.value='';pick.onchange()
             if(soloFocus||JSON.stringify(solo.frames)!==original)throw Error('Modified')
             return {events:solo.crossings.length,steps,added}
            }""")
            page.select_option('#crossingPick','0')
            page.locator('#crossingRun').click()
            page.wait_for_function('timer!==0')
            page.wait_for_function('timer===0')
            page.evaluate("()=>move(solo.crossings[0].first+2)")
            page.screenshot(path=str(LAB/('crossing-'+name+'.png')))
            assert not errors,errors
        print(result)
        save(LAB/'crossing-browser.json',result)
        browser.close()


if __name__=='__main__':run()
