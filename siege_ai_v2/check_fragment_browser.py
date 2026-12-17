"""Check anonymous estimates and overlay isolation on the two numeric VPG replays."""
from .baseline import LAB
from .check_crossing_browser import sync_playwright
from .check_peer_motion import browser


def check():
    with sync_playwright() as pw:
        app=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        for name in ('noir','mindset'):
            tab=app.new_page()
            errors=[]
            tab.on('pageerror',lambda e: errors.append(str(e)))
            tab.goto((LAB/f'extended-{name}.html').as_uri())
            print(name,tab.evaluate("""()=>{
              const paths=solo.contrast.filter(w=>w.method==='motion')
              const rings=[],arc=ctx.arc,raw=JSON.stringify(solo.frames)
              ctx.arc=function(x,y,r,...args){
                if(r===10)rings.push([x,y])
                return arc.call(this,x,y,r,...args)
              }
              el('soloMode').checked=true
              let n=0
              for(const w of paths){
                const {side,src,dst,end,start}=w
                if(contrast.next[side].get(src).key!==dst||contrast.prev[side].get(dst).key!==src)
                  throw Error('Endpoint mapping')
                for(const [j,[x,y]] of w.points.entries()){
                  const i=end+j+1
                  const group=contrast.frames[i][side]
                  if(group.length>11||new Set(group.map(p=>p[2])).size!==group.length)throw Error('Conflict')
                  for(const fill of [true,false]){
                    rings.length=0
                    el('soloFill').checked=fill
                    move(i)
                    const painted=rings.some(([a,b])=>Math.hypot(a-24-(x-14)*792/194,b-16-(y-11)*512/106)<.1)
                    if(fill!==painted)throw Error('Estimate visibility at '+i)
                  }
                  n++
                }
              }
              if(!n||JSON.stringify(solo.frames)!==raw)throw Error('Raw measurements changed')
              return {paths:paths.length,positions:n}
            }"""))
            assert not errors,errors
            tab.close()
        app.close()
    browser(LAB/'extended-noir.html')


if __name__=='__main__':check()

