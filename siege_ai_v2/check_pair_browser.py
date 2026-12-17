"""Verify every sample, original links and the ball-sequence navigation in Chrome."""
from .baseline import APP,LAB,save
import sys
sys.path.insert(0,str(APP/'target/ui-test-deps'))
from playwright.sync_api import sync_playwright
worker='--worker' in sys.argv
source=next((LAB/'opposing-integrated').glob('auto_1664581_*/pair-review.html')) if worker else LAB/'pair-review.html'
prefix='opposing' if worker else 'pair'
shape='--shapes' in sys.argv
if shape:
 source=LAB/'shape-review.html'
 prefix='shape'
if '--solo' in sys.argv:
 worker=True
 source=next((LAB/'solo-integrated').glob('auto_1664581*/pair-review.html'))
 prefix='solo-paired'
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
 page=browser.new_page(viewport=dict(width=1100,height=950))
 errors=[]
 page.on('pageerror',lambda e: errors.append(str(e)))
 page.goto(source.as_uri())
 assert not errors,errors
 result=page.evaluate("""()=>{
 if(data.lobbies){
  const rows=[...document.querySelectorAll('#roles nav')]
  const slots=data.lobbies.flatMap(l=>l.slots)
  if(rows.length!==22)throw Error('Missing lineup')
  rows.forEach((row,i)=>{
    const p=slots[i],a=row.querySelector('a')
    if(row.firstChild.textContent!==p.role+' · '+(p.name||'Unresolved'))throw Error('Name')
    if(p.name ? (!a||p.times.length<2||!a.href.endsWith('/'+data.views[Math.floor(i/11)].vod+'?t='+Math.floor(p.times[0])+'s')) : a)throw Error('Evidence')
  })
 }
 const seen=new Set()
 for(let n=0;n<starts.length;n++){
  seen.add(pos().join('/'))
  if(!el('counts').textContent.includes('Ball candidate'))throw Error('Missing ball')
  el('gold').click()
 }
 if(seen.size!==starts.length)throw Error('Loop')
 let count=0
 for(const [j,w] of data.windows.entries()){
  el('passage').value=j;el('passage').onchange()
  for(let i=0;i<w.matches.length;i++){
    el('seek').value=i;el('seek').oninput()
    if(!el('left').href.endsWith('/2953157619?t='+Math.floor(w.start+i/6)+'s')||!el('right').href.endsWith('/2953135352?t='+Math.floor(w.alternate+i/6)+'s'))throw Error('Link')
    if(w.shapes){
     if(!el('counts').textContent.startsWith(w.shapes.rows[i].flat().length+' shape pairs'))throw Error('Shape count')
     el('shapes').click()
     if(!el('counts').textContent.startsWith(w.matches[i].length+' peak pairs'))throw Error('Peak count')
     el('shapes').click()
    }
    count++
  }
 }
 draw(0,48)
 return [count,seen.size,el('counts').innerText]
}""")
 page.screenshot(path=str(LAB/f'{prefix}-review-preview.png'))
 assert not errors
 page.locator('#next').click()
 assert page.evaluate('pos()')==[0,49]
 page.locator('#prev').click()
 assert page.evaluate('pos()')==[0,48]
 page.set_viewport_size(dict(width=375,height=750))
 assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 browser.close()
 assert result[0]==(384 if worker or shape else 768) and result[1]>0
 print(result)
 save(LAB/f'{prefix}-browser.json',dict(samples=result[0],sequences=result[1],errors=errors))
