"""Count all added markers and verify smooth handoffs in a real browser."""
from .check_crossing_browser import sync_playwright,LAB,save


def run():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page(viewport=dict(width=1360,height=980))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        results={}
        for name in ['villarreal','mindset','noir']:
            page.goto((LAB/('contrast-'+name+'.html')).as_uri())
            assert not errors,errors
            results[name]=page.evaluate("""()=>{
             const original=JSON.stringify(solo.frames)
             let count=0,rings=0,joins=0,centres=[]
             const arc=ctx.arc,moveTo=ctx.moveTo
             ctx.arc=function(...a){if(a[2]===10)rings++;return arc.apply(ctx,a)}
             ctx.moveTo=function(...a){centres.push(a);return moveTo.apply(ctx,a)}
             for(const p of solo.contrast){
               for(const [j,xy] of p.points.entries()){
                 const t=p.end+j+1
                 rings=0;move(t)
                 const group=contrast.frames[t][p.side]
                 if(group.length>11||new Set(group.map(v=>v[2])).size!==group.length)throw Error('Collision')
                 if(rings!==contrast.frames[t].flat().filter(v=>!v[3]).length)throw Error('Estimates')
                 rings=0;el('soloFill').click()
                 if(rings||!el('readout').textContent.includes('0 estimated'))throw Error('Raw')
                 el('soloFill').click();count++
               }
               move(p.start-1);centres=[];draw(.5,true)
               const [x,y]=p.points.at(-1),[u,v]=solo.frames[p.start][p.side].find(a=>a[2]===p.dst)
               const X=24+((x+u)/2-14)*792/194,Y=16+((y+v)/2-11)*512/106
               if(!centres.some(([a,b])=>Math.hypot(X-a,Y-b)<.001))throw Error('Jump '+p.start)
               joins++
             }
             if(JSON.stringify(solo.frames)!==original)throw Error('Mutated')
             ctx.arc=arc;ctx.moveTo=moveTo
             move(solo.contrast.reduce((a,b)=>a.points.length>b.points.length?a:b).end+2)
             return {count,joins}
            }""")
            page.screenshot(path=str(LAB/('contrast-'+name+'.png')))
            assert not errors,errors
        print(results)
        save(LAB/'contrast-browser.json',results)
        browser.close()


if __name__=='__main__':run()
