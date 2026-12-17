"""Audit rendered marker opacity, including identity changes between samples."""
from .check_crossing_browser import sync_playwright,LAB,save
import sys


def run(tag):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page(viewport=dict(width=1360,height=980))
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto((LAB/(tag+'-review.html')).as_uri())
        report=page.evaluate("""()=>{
          const roles={},jumps=[]
          for(let t=0;t<tr.frames.length-1;t++){
            if(breaks.has(t+1))continue
            const a=interpolated(t,0),b=interpolated(t+1,0)
            const tests=[.1,.25,.49,.5,.51,.75,.9].map(v=>interpolated(t,v))
            for(const key of ['team','other']){
              for(const p of a[key]){
                const id=key==='team'?0:2,k=p[id]
                const q=b[key].find(r=>r[id]===k)
                if(!q)continue
                const role=id?'other':slots.find(s=>s.symbol===k)?.role||String(k)
                const r=roles[role]??={checked:0,dim:0,hidden:0,duplicate:0}
                r.checked++
                const seen=tests.map(s=>s[key].concat(s[key].entering||[]).filter(v=>v[id]===k))
                if(seen.some(v=>v.length>1))r.duplicate++
                const opacity=Math.min(...seen.map(v=>v.length?v[0].opacity??1:0))
                if(opacity<.99)r.dim++
                if(opacity<.5){
                  r.hidden++
                  jumps.push({t,role,p,q,opacity})
                }
              }
            }
          }
          return {roles,jumps}
        }""")
        if tag!='outlier':
            assert not report['jumps']
            assert all(not v['dim'] and not v['duplicate'] for v in report['roles'].values())
            if tag=='peak':
                page.select_option('#checkRole','disc')
                report['peak']=page.evaluate("""()=>{
                  const list=el('checkPath'),seen=new Set()
                  let n=0
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    if(!el('checkNote').textContent.includes('colour readings checked against'))continue
                    const s=motion.spans.find(p=>p.method==='colour peaks'&&p.left<index&&index<p.right&&p.key[0]===focus)
                    if(!s||seen.has(s)||!el('checkNote').textContent.includes('No player credit'))throw Error('Incorrect peak')
                    seen.add(s)
                    for(let i=s.left+1;i<s.right;i++){
                      const team=interpolated(i,0).team
                      if(team.filter(p=>p[0]===focus&&p[4]===0).length!==1||team.length>11)throw Error('Missing marker')
                      el('smooth').checked=false
                      if(interpolated(i,0).team.some(p=>p[0]===focus))throw Error('Raw contamination')
                      el('smooth').checked=true
                      n++
                    }
                  }
                  return [seen.size,n]
                }""")
                assert report['peak']==[4,43]
            if tag=='edge':
                page.select_option('#checkRole','disc')
                report['edge']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  let n=0
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    if(!el('checkNote').textContent.includes('paired colour readings'))continue
                    const s=motion.spans.find(p=>p.method==='paired radar edge'&&p.left<index&&index<p.right&&p.key[0]===focus)
                    if(!s||!el('checkNote').textContent.includes('No player credit'))throw Error('Incorrect edge')
                    for(let i=s.first_fill;i<=s.last_fill;i++){
                      const team=interpolated(i,0).team
                      if(team.filter(p=>p[0]===focus&&p[4]===0).length!==1||team.length>11)throw Error('Missing edge marker')
                      el('smooth').checked=false
                      if(interpolated(i,0).team.some(p=>p[0]===focus))throw Error('Raw contamination')
                      el('smooth').checked=true
                      n++
                    }
                  }
                  return n
                }""")
                assert report['edge']==17
            if tag in ('edge','partial','joint','colour','reset','excursion','disc','handoff'):
                page.select_option('#checkRole','joint')
                report['joint']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  const paths=motion.spans.filter(s=>s.method==='joint camera radar')
                  if(list.length!==paths.length)throw Error('Missing path')
                  let samples=0
                  for(const s of paths){
                    for(let i=s.first_fill;i<=s.last_fill;i++){
                      const k=s.key[0]
                      if(!anchorsByFrame.get(i).includes(s)||!motion.live_samples.includes(i)||
                         tr.frames[i].team.some(p=>p[0]===k))throw Error('Invalid anchor')
                      const dots=interpolated(i,0).team.filter(p=>p[0]===k)
                      if(dots.length!==1||dots[0][4]!==0)throw Error('Bad estimate')
                      samples++
                    }
                  }
                  for(let i=0;i<list.length;i++){
                    list.selectedIndex=i;list.onchange()
                    if(!el('checkNote').textContent.includes('No player credit'))throw Error('No warning')
                    if(!anchorsByFrame.get(index)?.some(s=>s.key[0]===focus&&s.method==='joint camera radar'))throw Error('Wrong seek')
                  }
                  el('smooth').checked=false
                  if(interpolated(index,0).team.some(p=>p[0]===focus))throw Error('Raw contamination')
                  el('smooth').checked=true
                  return samples
                }""")
                assert report['joint']>0
                if tag in ('colour','reset','excursion','disc','handoff'):
                    report['colour']=page.evaluate("""()=>{
                      const spans=motion.spans.filter(s=>s.colour_checks?.length)
                      const rb=spans.find(s=>s.key[0]===4&&s.left===804&&s.right===855)
                      if(!rb)throw Error('Missing RB sequence')
                      for(let i=804;i<855;i++){
                        for(const a of [0,.5]){
                          const team=interpolated(i,a).team
                          const dots=team.filter(p=>p[0]===4)
                          if(dots.length!==1||team.length>11)throw Error('Team cardinality')
                          if(i>804&&dots[0][4]!==0)throw Error('Credit')
                        }
                      }
                      const list=el('checkPath')
                      let count=0
                      for(let j=0;j<list.length;j++){
                        list.selectedIndex=j;list.onchange()
                        if(el('checkNote').textContent.includes('another role visible elsewhere'))count++
                      }
                      if(count!==spans.length)throw Error('Evidence mismatch')
                      focus=4;move(844)
                      if(!el('readout').textContent.includes('Teammate'))throw Error('Identity warning')
                      el('smooth').checked=false
                      if(interpolated(844,0).team.some(p=>p[0]===4))throw Error('Original conflict')
                      el('smooth').checked=true
                      return count
                    }""")
            if tag=='handoff':
                page.select_option('#checkRole','handoff')
                report['handoff']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  if(list.length!==2)throw Error('Missing RCB handoff')
                  let samples=0
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    const s=motion.spans.find(p=>p.method==='sensor handoff'&&p.left<index&&index<p.right)
                    if(focus!==6||!s||!el('checkNote').textContent.includes('No player credit'))throw Error('Wrong handoff')
                    for(let i=s.left+1;i<s.right;i++){
                      const team=interpolated(i,0).team
                      if(team.filter(p=>p[0]===6&&p[4]===0).length!==1||team.length>11)throw Error('Bad RCB')
                      el('smooth').checked=false
                      if(interpolated(i,0).team.some(p=>p[0]===6))throw Error('Raw contamination')
                      el('smooth').checked=true
                      samples++
                    }
                  }
                  return samples
                }""")
                assert report['handoff']==53
            if tag in ('disc','handoff'):
                page.select_option('#checkRole','disc')
                report['discs']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  const paths=motion.spans.filter(s=>s.method==='disc motion')
                  if(list.length!==paths.length||!paths.length)throw Error('Missing disc path')
                  let samples=0
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    if(!el('checkNote').textContent.includes('No player credit'))throw Error('Warning')
                    const s=paths.find(p=>p.left<index&&index<p.right&&p.key[0]===focus)
                    if(!s||!el('anchorText').textContent.includes('matched disc centres'))throw Error('Wrong path')
                    for(let i=s.left+1;i<s.right;i++){
                      const dots=interpolated(i,0).team.filter(p=>p[0]===focus)
                      if(dots.length!==1||dots[0][4]!==0||breaks.has(i))throw Error('Bad estimate')
                      el('smooth').checked=false
                      if(interpolated(i,0).team.some(p=>p[0]===focus))throw Error('Raw contamination')
                      el('smooth').checked=true
                      samples++
                    }
                  }
                  return {paths:paths.length,samples}
                }""")
            if tag in ('centre','partial'):
                page.select_option('#checkRole','curve')
                report['centres']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  let samples=0
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    if(!el('checkNote').textContent.includes('paired disc centres'))continue
                    const s=anchorsByFrame.get(index).find(s=>s.key[0]===focus&&s.method==='camera and disc centres')
                    for(let i=s.left+1;i<s.right;i++){
                      const hits=interpolated(i,0).team.filter(p=>p[0]===focus)
                      if(hits.length!==1||hits[0][4]!==0)throw Error('Incorrect centre fill')
                      if(tr.frames[i].team.some(p=>p[0]===focus))throw Error('Raw point replaced')
                      samples++
                    }
                  }
                  return samples
                }""")
                assert report['centres']==87
            if tag in ('icon','centre','partial'):
                page.select_option('#checkRole','curve')
                report['icons']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  let samples=0
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    if(!el('checkNote').textContent.includes('Ball icon overlap'))continue
                    const s=anchorsByFrame.get(index).find(s=>s.key[0]===focus&&s.method==='ball icon occlusion')
                    for(let i=s.left+1;i<s.right;i++){
                      const hits=interpolated(i,0).team.filter(p=>p[0]===focus)
                      if(hits.length!==1||hits[0][4]!==0)throw Error('Incorrect icon fill')
                      samples++
                    }
                  }
                  return samples
                }""")
                assert report['icons']==15
            if tag=='curve':
                for mode in ('curve','blackout'):
                    page.select_option('#checkRole',mode)
                    page.evaluate("""mode=>{
                      const list=el('checkPath')
                      if(list.length!==4)throw Error('Missing '+mode+' paths')
                      for(let j=0;j<list.length;j++){
                        list.selectedIndex=j;list.onchange()
                        if(!el('checkNote').textContent.includes('No player credit')||
                           !anchorsByFrame.get(index)?.some(s=>s.key?.[0]===focus&&s.method===
                            (mode==='curve'?'camera curve':'camera during radar loss')))throw Error('Failed to seek '+mode)
                      }
                    }""",mode)
                report['role_trace']=page.evaluate("""()=>{
                  const list=el('logPlayer'),before=JSON.stringify(data.player_log)
                  const shown=[]
                  for(const [j,p] of data.player_log.players.entries()){
                    list.selectedIndex=j;list.onchange()
                    const slot=tr.slots.find(s=>s.uid===p.uid&&s.exact_reads>=2&&s.symbol===p.position_review?.symbol)
                    if(el('roleTrace').hidden===!!slot)throw Error('Incorrect role link '+j)
                    if(!slot)continue
                    shown.push(slot.role)
                    for(const [id,label] of [['roleEstimate','Replay estimate'],['roleLoss','Missing position']]){
                      if(el(id).disabled)continue
                      el(id).click()
                      if(!el('roleTraceState').textContent.startsWith(label)||focus!==slot.symbol)throw Error('Cannot seek '+label)
                    }
                  }
                  list.selectedIndex=data.player_log.players.findIndex(p=>p.lobby_role==='RCB')
                  list.onchange();move(1837)
                  if(!el('roleTraceState').textContent.includes('Replay estimate'))throw Error('Role estimate missing')
                  el('smooth').checked=false;draw()
                  if(!el('roleTraceState').textContent.includes('hidden in raw view'))throw Error('Estimate appears raw')
                  el('smooth').checked=true;draw()
                  if(before!==JSON.stringify(data.player_log))throw Error('Log changed')
                  return shown
                }""")
                page.locator('#roleTrace').screenshot(path=str(LAB/'curve-role-trace.png'))
                report['hud']=page.evaluate("""()=>{
                  for(const [i,msg] of [[2889,'start of the half'],[4319,'score change to 0-1'],[4395,'resumed']]){
                    move(i)
                    if(!el('gapCount').textContent.includes(msg))throw Error('Missing context '+i)
                  }
                  return motion.hud_losses.length
                }""")
                assert report['hud']==13
                report['curve']=page.evaluate("""()=>{
                  const paths=motion.spans.filter(s=>s.method==='camera curve')
                  let samples=0
                  for(const s of paths){
                    const k=s.key[0]
                    for(let i=s.left+1;i<s.right;i++){
                      describeAnchors(i,true)
                      if(!el('anchorText').textContent.includes('supporting radar'))throw Error('Missing evidence')
                      for(const a of [0,.25,.5,.75]){
                        const p=interpolated(i,a).team.filter(p=>p[0]===k)
                        if(p.length!==1||p[0][4]!==0||(p[0].opacity??1)<.99)throw Error('Camera dot lost')
                      }
                      samples++
                    }
                  }
                  const p=interpolated(1837,0).team.find(p=>p[0]===6)
                  if(!p||Math.hypot(p[1]-171,p[2]-53)>1)throw Error('Incorrect RCB')
                  el('smooth').checked=false
                  const raw=interpolated(1837,0).team.find(p=>p[0]===6)
                  if(!raw||raw[1]!==176||raw[2]!==64)throw Error('Missing raw RCB')
                  el('smooth').checked=true
                  return {windows:paths.length,samples}
                }""")
                assert report['curve']==dict(windows=4,samples=70)
            if tag in ('blackout','curve'):
                report['blackout']=page.evaluate("""()=>{
                  const gaps=motion.spans.filter(s=>s.method==='camera during radar loss')
                  let samples=0
                  for(const s of gaps){
                    for(let i=s.left+1;i<s.right;i++){
                      const k=s.key[0]
                      if(tr.frames[i].team.length||tr.frames[i].other.length)throw Error('HUD present')
                      describeAnchors(i,true)
                      if(!el('anchorText').textContent.includes('body visible throughout'))throw Error('Missing evidence')
                      for(const a of [0,.25,.5,.75]){
                        const p=interpolated(i,a).team.filter(p=>p[0]===k)
                        if(p.length!==1||p[0][4]!==0||(p[0].opacity??1)<.99)throw Error('Camera dot lost')
                      }
                      samples++
                    }
                  }
                  return {windows:gaps.length,samples}
                }""")
                assert report['blackout']==dict(windows=4,samples=24)
            if tag in ('flight-final','blackout','curve'):
                report['flight']=page.evaluate("""()=>{
                  const count={replaced:0,hidden:0,estimates:0,guards:0}
                  for(let i=0;i<tr.frames.length;i++){
                    const hidden=motion.withheld_ball_jumps[i],fixed=motion.flight_disputes[i]
                    const added=anchorsByFrame.get(i)?.some(s=>s.method==='staggered ball')
                    if(!hidden&&!fixed&&!added&&!motion.flight_checks[i])continue
                    el('smooth').checked=true
                    describeAnchors(i,true)
                    const msg=el('anchorText').textContent
                    if(motion.flight_checks[i]){
                      if(!msg.includes('Contact withheld'))throw Error('Missing contact explanation '+i)
                      count.guards++
                    }
                    if(hidden||fixed||added){
                      if(!msg.includes(hidden?'jump hidden':fixed?'unsupported jump':'adjacent radar'))throw Error('Missing explanation '+i)
                      for(const a of [0,.25,.5,.75]){
                        const p=interpolated(i,a).ball
                        if(hidden?!!p:!p||!p.every(Number.isFinite))throw Error('Bad ball '+i)
                      }
                      count[hidden?'hidden':fixed?'replaced':'estimates']++
                    }
                    el('smooth').checked=false
                    if(interpolated(i,.5)!==tr.frames[i])throw Error('Changed observation '+i)
                    el('smooth').checked=true
                  }
                  return count
                }""")
                assert min(report['flight'].values())>0
            if tag=='opening':
                page.select_option('#checkRole','opening')
                report['opening']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  if(list.length!==10)throw Error('Missing opening paths')
                  const paths=[]
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    const s=motion.spans.find(p=>p.method==='kickoff rings'&&p.left<=index&&index<p.right&&p.key[0]===focus)
                    if(!s||!el('checkNote').textContent.includes('No player credit'))throw Error('Bad opening evidence')
                    for(let i=s.left;i<s.right;i++){
                      const team=interpolated(i,0).team
                      if(team.filter(p=>p[0]===focus&&p[4]===0).length!==1||team.length>11)throw Error('Missing ring')
                      if(!anchorsByFrame.get(i)?.includes(s))throw Error('Missing ring explanation')
                      if(!interpolated(i,0).ball)throw Error('Missing kickoff ball')
                      el('smooth').checked=false
                      if(interpolated(i,0).team.some(p=>p[0]===focus))throw Error('Raw contamination')
                      el('smooth').checked=true
                    }
                    paths.push([focus,s.left,s.right,s.ticks.length])
                  }
                  return paths
                }""")
            if tag=='short':
                page.select_option('#checkRole','short')
                report['short']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  const expected=motion.spans.filter(s=>s.method==='two-way motion')
                  if(!list.length||list.length!==expected.length)throw Error('Missing short path')
                  const windows=[]
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    const s=expected.find(p=>p.left<index&&index<p.right&&p.key[0]===focus)
                    if(!s||!el('checkNote').textContent.includes('No player credit'))throw Error('Bad short evidence')
                    if(!s.camera_checks.length&&!s.ticks.length)throw Error('No supporting observation')
                    for(let i=s.left+1;i<s.right;i++){
                      const team=interpolated(i,0).team
                      if(team.filter(p=>p[0]===focus&&p[4]===0).length!==1||team.length>11)throw Error('Bad marker')
                      el('smooth').checked=false
                      if(interpolated(i,0).team.some(p=>p[0]===focus))throw Error('Raw contamination')
                      el('smooth').checked=true
                    }
                    windows.push([focus,s.left,s.right,s.ticks.length,s.camera_checks.length])
                  }
                  return windows
                }""")
                assert sum(p[0]==6 for p in report['short'])>=2
            if tag=='sparse':
                page.select_option('#checkRole','sparse')
                report['sparse']=page.evaluate("""()=>{
                  const list=el('checkPath')
                  if(!list.length)throw Error('Missing sparse path')
                  const paths=[]
                  for(let j=0;j<list.length;j++){
                    list.selectedIndex=j;list.onchange()
                    const s=motion.spans.find(p=>p.method==='sparse colour motion'&&p.left<index&&index<p.right&&p.key[0]===focus)
                    if(!s||!el('checkNote').textContent.includes('No player credit'))throw Error('Bad evidence')
                    for(let i=s.left+1;i<s.right;i++){
                      const team=interpolated(i,0).team
                      if(team.filter(p=>p[0]===focus&&p[4]===0).length!==1||team.length>11)throw Error('Bad marker')
                      el('smooth').checked=false
                      if(interpolated(i,0).team.some(p=>p[0]===focus))throw Error('Raw contamination')
                      el('smooth').checked=true
                    }
                    paths.push([focus,s.left,s.right,s.regular.length,s.camera_checks.length])
                  }
                  return paths
                }""")
                assert any(p[:3]==[6,2146,2195] for p in report['sparse'])
            page.locator('#roleCoverage summary').click()
            report['coverage']=page.evaluate("""()=>{
              const {summary,complete,blank}=roleCoverageAudit
              const times=new Set(motion.live_samples)
              const categories={}
              let missing=0,passages=0,resets=0
              const roles={}
              for(const [j,s] of summary.entries()){
                if(s.raw+s.estimated+s.missing!==times.size)throw Error('Missing samples')
                if(!s.gaps.length)continue
                el('coverageRows').rows[j].querySelector('button').click()
                const list=el('missingPassage'),seen=new Set()
                if(list.length!==s.gaps.length)throw Error('Passage count')
                for(const [i,g] of s.gaps.entries()){
                  list.selectedIndex=i;list.onchange()
                  if(index<g.start||index>g.end||focus!==s.k||!el('smooth').checked)throw Error('Seek')
                  if(el('missingSource').href!==href(tr.start+Math.max(0,g.start-tr.fps)/tr.fps))throw Error('VOD')
                  const reset=data.camera?.radar_resets?.find(r=>r.first<=g.end&&r.return_frame>g.start)
                  if(reset){
                    if(!list.selectedOptions[0].text.includes('Team reset')||
                       !el('missingNote').textContent.includes(fmt(tr.start+reset.return_frame/tr.fps)))throw Error('Missing reset')
                    resets++
                  }else if(list.selectedOptions[0].text.includes('Team reset'))throw Error('Wrong reset')
                  if(g.category){
                    const kind=reset?'Team reset':breaks.has(g.start)||breaks.has(g.end+1)||!times.has(g.start-1)||!times.has(g.end+1)?'Play boundary':g.end-g.start<tr.fps?'Brief loss':'Long loss'
                    if(g.category!==kind||!list.selectedOptions[0].text.includes(kind)||!el('gapSummary').textContent.includes(kind))throw Error('Incorrect gap classification')
                    const c=categories[kind]??={passages:0,samples:0}
                    c.passages++
                    c.samples+=g.end-g.start+1
                  }
                  passages++
                  for(let t=g.start;t<=g.end;t++){
                    if(!times.has(t)||seen.has(t)||t>g.start&&breaks.has(t))throw Error('Invalid timeline')
                    if(interpolated(t,0).team.some(p=>p[0]===s.k))throw Error('Visible marker')
                    seen.add(t)
                  }
                }
                if(s.missing!==seen.size)throw Error('Missing evidence')
                missing+=seen.size
                roles[s.role]=[s.raw,s.estimated,s.missing,s.gaps.length]
              }
              return {roles,missing,passages,complete,blank,resets,categories,live:times.size}
            }""")
            print(report['coverage'])
            page.evaluate("()=>el('coverageRows').querySelectorAll('button').forEach(b=>{if(b.textContent==='RCB')b.click()})")
            page.locator('#roleCoverage').scroll_into_view_if_needed()
            page.locator('#roleCoverage').screenshot(path=str(LAB/(tag+'-coverage.png')))
        print(report['roles'],len(report['jumps']))
        print(report['jumps'][:3])
        save(LAB/(tag+'-visibility.json'),report)
        assert not errors,errors
        browser.close()


if __name__=='__main__':run(sys.argv[1])
