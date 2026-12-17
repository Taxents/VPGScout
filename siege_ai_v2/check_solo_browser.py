"""Exercise direct, interpolated and camera views on the same timeline."""
from .baseline import APP,LAB,save
import sys
sys.path.insert(0,str(APP/'target/ui-test-deps'))
from playwright.sync_api import sync_playwright
source=LAB/'solo-review'/'lineup.html'
if '--worker' in sys.argv:source=next((LAB/'solo-integrated').glob('auto_1664581*/lineup.html'))
weak='--weak' in sys.argv
if weak:source=LAB/'weak-review.html'
seven='--seven' in sys.argv
fade='--fade' in sys.argv or seven
if fade:source=LAB/'fade-review/lineup.html'
if seven:source=LAB/'seven-review/lineup.html'
prefix='seven' if seven else 'fade' if fade else 'weak' if weak else 'solo'
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
    page=browser.new_page(viewport=dict(width=1360,height=980))
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.goto(source.as_uri())
    assert not errors,errors
    result=page.evaluate("""()=>{
     let count=0,est=0
     for(let i=0;i<solo.frames.length;i+=9){
       move(i)
       const pts=(unclassified.get(i)??(contrast?.frames??solo.frames)[i]).flat()
       const n=pts.filter(p=>p[3]===0).length
       if(!el('readout').textContent.startsWith((pts.length-n)+' detected · '+n+' estimated'))throw Error('Missing counts '+i)
       if(n){
        el('soloFill').click()
        if(!el('readout').textContent.includes('0 estimated'))throw Error('Raw toggle')
        el('soloFill').click()
        est++
       }
       if(index!==i||el('source').href!==new URL(href(solo.start+i/6)).href)throw Error('Source link')
       draw(.5,true)
       count++
     }
     move(648);el('soloMode').click()
     if(el('pitch').width!==960||index!==648)throw Error('Camera switch')
     el('soloMode').click()
     if(el('pitch').width!==840||index!==648)throw Error('Radar switch')
     el('soloNext').click()
     if(!solo.frames[index].every(g=>g.length>=9))throw Error('Navigation')
     move(648)
     return {count,est}
    }""")
    if weak or fade:
        result['paint']=page.evaluate("""()=>{
          let samples=0
          for(let i=1;i<solo.frames.length-1;i++){
            const groups=(contrast?.frames??solo.frames)[i]
            const test=groups.flatMap((g,s)=>g.map(p=>[p,s])).find(([p,s])=>!p[3]&&
             groups.flat().every(q=>q===p||Math.hypot(q[0]-p[0],q[1]-p[1])>5)&&
             (!solo.ball[i]||Math.hypot(solo.ball[i][0]-p[0],solo.ball[i][1]-p[1])>5))
            if(!test)continue
            move(i)
            const [p,s]=test
            const px=()=>ctx.getImageData(Math.floor(24+(p[0]-14)*792/194),Math.floor(16+(p[1]-11)*512/106),1,1).data.slice(0,3).join(',')
            const expected=s?'255,139,121':'128,223,255'
            if(px()!==expected)throw Error('Invisible estimate '+i+' '+px()+' '+expected+' '+JSON.stringify(test))
            el('soloFill').click()
            if(px()===expected)throw Error('Still visible on raw '+i)
            el('soloFill').click()
            samples++
          }
          return samples
        }""")
        assert result['paint']>200
    if fade:
        result['recovered']=page.evaluate("""()=>{
          const pick=el('fadePick')
          let count=0
          for(let j=1;j<pick.options.length;j++){
            pick.selectedIndex=j;pick.onchange()
            const s=soloFocus
            if(!s.fade||index!==s.first||!el('soloFill').checked)throw Error('Recovery seek')
            for(let t=s.first;t<=s.end;t++){
              if(!solo.frames[t][0].some(p=>p[2]===s.key&&p[3]===0))throw Error('Wrong marker')
              count++
            }
            if(!solo.frames[s.anchor][0].some(p=>p[2]===s.key&&p[3]>0))throw Error('Missing anchor')
          }
          if(count!==solo.stats[0].extended)throw Error('Missing spans')
          pick.selectedIndex=1;pick.onchange()
          return count
        }""")
        page.locator('#fadeTools summary').click()
        page.locator('#soloFill').click()
        page.locator('#fadeRun').click()
        page.wait_for_function('index>=soloFocus.first')
        assert not page.locator('#soloFill').is_checked()
        page.evaluate("stop();el('soloFill').click()")
    assert page.locator('#lobbyProof table button').count()==8
    page.locator('#lobbyProof table button').first.click()
    page.wait_for_function('soloFocus && index>soloFocus.first')
    page.locator('#play').click()
    n=page.locator('#soloPick option').count()
    spans=page.evaluate('offBallExamples(solo)')
    assert len(spans)==n and n>0
    assert page.evaluate("""()=>{
     const invalid=Array.from({length:13},()=>[[],[]])
     return offBallExamples({frames:invalid,ball:Array(13).fill(null)}).length===0
    }""")
    save(LAB/(prefix+'-runs.json'),spans)
    print('Off-ball examples',n)
    if n:
        for i in range(n):
            page.locator('#soloPick').select_option(str(i))
            page.evaluate("el('soloPick').onchange()")
            assert page.evaluate('index===soloFocus.first&&soloFocus.near>=6&&soloFocus.peers>=4')
        page.locator('#soloRun').click()
        page.wait_for_function('index>soloFocus.first')
        page.locator('#play').click()
    page.evaluate('move(648)')
    if weak or fade:
        assert 'Blue triangles' in page.locator('#viewLegend').inner_text()
        page.evaluate("el('soloMode').click()")
        assert 'Camera positions' in page.locator('#viewLegend').inner_text()
        page.evaluate("el('soloMode').click();el('pitch').scrollIntoView({block:'center'})")
    page.screenshot(path=str(LAB/(prefix+'-preview.png')))
    page.locator('#play').click()
    page.wait_for_function('index>649')
    page.locator('#play').click()
    assert not errors,errors
    assert result['count']>=670 and result['est']>20
    print(result)

    import json,tempfile
    from pathlib import Path
    from .lineup_report import write_view
    with tempfile.TemporaryDirectory(dir=LAB) as tmp:
        for folder in ('paired-worker','opposing-integrated'):
            raw=next((LAB/folder).glob('auto_*/lineup.html')).read_text(encoding='utf8')
            data=json.JSONDecoder().raw_decode(raw.split('const data=')[1])[0]
            target=Path(tmp)/(folder+'.html')
            write_view(data,target)
            page.goto(target.as_uri())
            assert not page.locator('#soloOptions').is_visible()
            assert page.evaluate('!solo&&timeline.frames.length>5000')
            page.evaluate('move(648);draw(.5,true)')
            assert not errors,errors
    save(LAB/(prefix+'-browser.json'),dict(result,errors=errors,examples=n,
        legacy=['paired-worker','opposing-integrated'],worker='--worker' in sys.argv))
    browser.close()
