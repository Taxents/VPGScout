from .check_crossing_browser import sync_playwright,LAB,save
from .check_replay_repair import inspect


def run():
    import sys
    outlier='--outlier' in sys.argv
    prefix='visibility' if '--visibility' in sys.argv else 'outlier' if outlier else 'interleaved'
    if '--joint' in sys.argv:prefix='joint'
    if '--colour' in sys.argv:prefix='colour'
    outlier=outlier or prefix in ('visibility','joint','colour')
    path=LAB/(prefix+'-review.html')
    motion=inspect(path)
    assert not any(d['duplicates'] or d['blink'] for d in motion['roles'].values())
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page(viewport=dict(width=1360,height=980))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(path.as_uri())
        page.select_option('#checkRole','gaps')
        result=page.evaluate("""()=>{
          const list=el('checkPath')
          if(list.options.length!==motion.unresolved.length)throw Error('Missing gaps')
          let steps=0
          for(const [j,g] of motion.unresolved.entries()){
            list.selectedIndex=j;list.onchange()
            if(focus!==g.symbol||index<=g.left||index>=g.right)throw Error('Seek')
            if(!el('checkNote').textContent.includes('No player credit'))throw Error('Missing caution')
            if(el('checkSource').href!==href(tr.start+Math.max(0,g.left-tr.fps)/tr.fps))throw Error('Clock')
            for(let i=g.left+1;i<g.right;i++){
              if(interpolated(i,0).team.some(p=>p[0]===g.symbol))throw Error('Existing marker')
              steps++
            }
          }
          const arc=ctx.arc
          let rings=0
          ctx.arc=function(x,y,r,...args){
            const pt=new DOMPoint(x,y).matrixTransform(this.getTransform())
            if(pt.x<r+1||pt.y<r+1||pt.x+r+1>this.canvas.width||pt.y+r+1>this.canvas.height)
              throw Error('Clipped marker '+index+' '+[pt.x,pt.y,r])
            rings++;return arc.call(this,x,y,r,...args)
          }
          for(let t=0;t<tr.frames.length;t++){
            index=t;focus=tr.frames[t].team[0]?.[0]??0
            draw(.5,true)
            if(!ctx.getTransform().isIdentity)throw Error('Persistent offset')
          }
          ctx.arc=arc
          return {gaps:list.length,steps,rings}
        }""")
        if outlier:
            page.select_option('#checkRole','issues')
            page.evaluate("""()=>{
              const list=el('checkPath')
              list.selectedIndex=list.length-1;list.onchange()
              if(index!==3136||focus!==13||!el('readout').textContent.includes('Identity withheld'))throw Error('Missing rejection')
              for(let i=3131;i<3148;i++){
                if(interpolated(i,0).team.some(p=>p[0]===13&&p[1]>30))throw Error('False keeper')
              }
            }""")
            page.uncheck('#smooth')
            page.evaluate('()=>move(3136)')
            page.screenshot(path=str(LAB/(prefix+'-keeper-cross.png')))
            page.check('#smooth')
        page.select_option('#checkRole','gap-6')
        assert page.locator('#checkPath option').count()==(46 if prefix in ('joint','colour') else 47)
        page.locator('#checkRole').scroll_into_view_if_needed()
        page.screenshot(path=str(LAB/(prefix+'-gaps.png')))
        page.click('#comparePath')
        assert not page.is_checked('#smooth')
        page.click('#reviewPath')
        assert page.is_checked('#smooth')
        assert not errors,errors
        print(result)
        save(LAB/(prefix+'-browser.json'),dict(result,roles=motion['roles']))
        browser.close()


if __name__=='__main__':run()
