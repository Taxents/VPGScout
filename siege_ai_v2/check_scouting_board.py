"""Exercise all participant routes, moment links, side filtering and playback in Chrome."""
from argparse import ArgumentParser
from pathlib import Path
from .scouting_audit import DB
from .check_crossing_browser import sync_playwright


def verify(base):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--disable-gpu","--mute-audio"])
        page=browser.new_page(viewport=dict(width=1370,height=872))
        exceptions=[]
        page.on("pageerror",lambda e: exceptions.append(str(e)))
        checked=[]
        for folder in sorted(base.glob("*")):
            if not (folder/"insights.json").is_file():continue
            page.goto((folder/"index.html").resolve().as_uri())
            page.wait_for_function("document.getElementById('matchMode').getAttribute('aria-pressed')==='true'")
            assert not exceptions,exceptions
            record=page.evaluate("""()=>{
             const byUid=new Map(data.players.map(p=>[p.uid,p]))
             const notes=data.tactics.moments
             function check(ok,why){if(!ok)throw Error(data.id+' '+why)}
             check(Number($('tally').textContent)===notes.length,'match filter')
             check($('workbench').hidden&&!$('scoutingSheet').hidden&&!playing,'scout first')
             const overview=Object.fromEntries([...$('overview').children].map(el=>[el.firstChild.textContent,Number(el.lastChild.textContent)]))
             check(overview['Ball flights']===notes.filter(e=>e.kind==='flight').length,'flight total')
             check(overview['Unresolved plays']===data.control.spells.filter(e=>e.eligible&&['end','unresolved'].includes(e.outcome)).length,'outcome total')
             check(document.querySelectorAll('.goalRow').length===data.tactics.finishes.length,'goal index')
             for(const f of data.tactics.finishes){
              check(!ballVisible(f.after),'invented post-goal trajectory')
              const goal=notes.find(e=>e.kind==='finish'&&e.at===f.at)
              check(goal&&!goal.person&&goal.scoring===f.club,'score attribution')
              document.querySelector('.goalRow[data-moment="'+goal.id+'"]').click()
              check(selectedAction.id===goal.id&&t===goal.at,'wrong goal')
              if(Number.isInteger(goal.related)){
               $('connected').click()
               check(selectedAction.id===goal.related,'missing earlier play')
               $('connected').click()
               check(selectedAction.id===goal.id,'wrong later goal')
              }
              $('scoutTab').click()
             }
             const links=notes.filter(e=>e.person)
             let empty=0
             for (const p of data.players){
              $('query').value=p.uid
              $('query').oninput()
              const found=notes.filter(e=>e.person?.uid===p.uid)
              check($('subject').textContent===p.username,'wrong subject '+p.uid)
              check(!selectedAction&&!playing&&$('workbench').hidden&&!$('scoutingSheet').hidden,'stale review on switch')
              const sample=data.tactics.profiles[p.uid]
              if(found.length){
               const n=sample.counts
               check(n.observed<=found.length&&n.observed===n.controls+n.support+n.defence,'overcount')
               check(n.controls===n.teammate+n.opponent+n.unclear,'unexplained outcomes')
               check(n.tight===n.kept+n.under_change+n.under_unclear&&n.tight<=n.measured,'pressure denominator')
               check(document.querySelectorAll('.mapPin').length===n.located,'player map count')
               for(const pin of [...document.querySelectorAll('.mapPin')]){
                const marker=notes[Number(pin.dataset.moment)]
                check(marker.person.uid===p.uid,'wrong map owner')
               }
               const example=document.querySelector('.clipLine')
               example.click()
               check(selectedAction?.id===Number(example.dataset.moment),'wrong example')
               $('scoutTab').click()
               check(location.hash==='#u'+p.uid&&selectedAction===null&&nextPaint===null,'report return')
              }else check(document.querySelector('.sheetEmpty')&&!document.querySelector('.mapPin'),'unsupported action map')
              $('playsTab').click()
              check($('moments').children.length===found.length,'wrong count '+p.uid)
              if(found.length){
               const current=selectedAction
               check(current.person.uid===p.uid&&t>=current.start&&t<current.end,'wrong actor')
               check($('proof').textContent.includes(p.username),'missing provenance')
               check(location.hash==='#u'+p.uid+'/m'+current.id,'incorrect deep link')
               $('refocus').click()
               check(selectedAction.id===current.id&&$('subject').textContent===p.club,'team change')
               $('refocus').click()
               check(selectedAction.id===current.id&&$('subject').textContent===p.username,'player return')
              }else{
               empty++
               check(selectedAction===null&&!$('nothing').hidden&&$('proof').textContent==='','stale named evidence')
              }
              if(!p.reported)check(!$('stats').textContent.includes('VPG rating'),'withheld counters')
             }
             for (const [i,club] of ['home','away'].entries()){
              $(club+'Mode').click()
              check($('roster').options.length===11,'team size')
              for(const phase of ['attack','defend']){
               const sw=document.querySelector('.sheetSwitch [data-key="'+phase+'"]')
               check(sw,'missing phase')
               sw.click()
               const side=i^data.tactics.orientation
               const structure=data.tactics.teams.find(e=>e.side===side).structure[phase]
               if(structure.points){
                check(structure.points.length===10&&structure.n<=structure.eligible,'shape size')
                document.querySelector('.mapJump').click()
                check(selectedAction?.kind==='shape'&&selectedAction?.side===side&&t===structure.at,'shape example')
                $('scoutTab').click()
               }
              }
              $('playsTab').click()
              for (const child of $('moments').children){
               const e=notes[Number(child.id.slice(7))]
               check(e.kind==='finish'||(e.side!==null&&(data.tactics.orientation^e.side)===i),'wrong side')
              }
             }
             $('matchMode').click()
             $('playsTab').click()
             for(const phase of [...$('phase').options]){
              $('phase').value=phase.value;$('phase').onchange()
              check($('moments').children.length===notes.filter(e=>!phase.value||e.phase===phase.value||e.tags?.includes(phase.value)).length,'phase filter')
             }
             $('phase').value='';$('phase').onchange()
             $('findMoment').value='~~never a moment~~';$('findMoment').oninput()
             check(!selectedAction&&$('moments').children.length===0,'stale moment')
             $('nothing').querySelector('button').click()
             check($('moments').children.length===notes.length,'reset')
             for(const e of notes){
              $('moment-'+e.id).click()
              pause()
              check(selectedAction.id===e.id&&t<=e.start,'moment binding')
              check(nextPaint===null&&!playing,'idle redraw')
              seek(e.start)
              check($('link').href.includes('/'+data.vod+'?t='),'primary feed')
              const steps=$('steps').children
              const normal=e.steps?.length||0
              const detail=e.person&&data.tactics.details?.[e.person.uid]?.actions.find(a=>a.id===e.id)
              const cue=detail&&detail.at+detail.proof.offset
              const jump=detail?.proof.offset&&cue>=selectedAction.windowStart&&cue<=selectedAction.windowEnd
              check(steps.length===normal+(jump?1:0),'incorrect decision stage count for moment '+e.id)
              for(let i=0;i<normal;i++){
               steps[i].click()
               check(!playing&&t===e.steps[i].at&&$('stepNote').textContent===e.steps[i].note,'incorrect decision time')
              }
              if(jump){
               const button=steps[normal]
               check(button.firstChild?.nodeValue==='Identity cue','missing identity stage at '+e.id)
               const gap=e.separation?.find(p=>p.at===cue)
               if(gap)check(button.querySelector('span')?.textContent===' · '+gap.gap+' m','incorrect gap at cue')
               button.click()
               check(!playing&&t===cue&&$('stepNote').textContent.includes('provisional'),'incorrect identity time')
              }
             }
             return [data.id,byUid.size,notes.length,links.length,empty]
            }""")
            assert not exceptions,exceptions
            page.click("#replayMoment")
            page.wait_for_function("playing && nextPaint!==null")
            page.click("#play")
            assert page.evaluate("!playing&&nextPaint===null")
            # A copy of the complete URL must take a scout back to the same moment.
            url=page.url
            pos=page.evaluate("selectedAction.id")
            page.reload()
            assert page.url==url and page.evaluate("selectedAction.id")==pos
            for w,h in ((390,844),(1024,768),(1370,872)):
                page.set_viewport_size(dict(width=w,height=h))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(w,folder)
            assert not exceptions,exceptions
            print("fixture, players, moments, candidates, unlinked players",record,flush=True)
            checked.append(record)
        browser.close()
        if not checked:raise ValueError("no modern reports")
        print("Verified",len(checked),"reports and",sum(r[2] for r in checked),"sequences")


if __name__=="__main__":
    ap=ArgumentParser()
    ap.add_argument("base",type=Path,nargs="?",default=DB.parent/"scouting-evidence")
    verify(ap.parse_args().base)
