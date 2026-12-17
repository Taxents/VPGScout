from .check_crossing_browser import sync_playwright,LAB,save


def run():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page(viewport=dict(width=1360,height=980))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        results={}
        for name,path in [('noir','seven-review/lineup'),('mindset','seven-mindset')]:
            page.goto((LAB/(path+'.html')).as_uri())
            assert not errors,errors
            results[name]=page.evaluate("""()=>{
             let count=0,samples=0
             for(const [t,row] of unclassified){
               move(t)
               if(solo.frames[t].flat().length||solo.ball[t]||row.flat().some(p=>p[2]>=0))throw Error('Isolation')
               if(!el('playbackTitle').textContent.includes('unconfirmed'))throw Error('Status')
               if(el('source').href!==href(solo.start+t/6))throw Error('Source')
               for(const checked of [false,true]){
                 el('soloFill').checked=checked;draw()
                 if(!el('readout').textContent.startsWith(row.flat().length+' detected · 0 estimated'))throw Error('Count')
               }
               draw(.5,true);count+=row.flat().length;samples++
             }
             if(solo.start===4967)move(4278)
             return {count,samples}
            }""")
            if name=='mindset':page.screenshot(path=str(LAB/'visible-mindset.png'))
            assert not errors,errors
        print(results)
        save(LAB/'visible-browser.json',results)
        browser.close()


if __name__=='__main__':run()
