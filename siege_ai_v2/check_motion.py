"""Reproduce the masked-position calibration and exercise the real standalone replay."""
import json,sys
import numpy as np
from .baseline import LAB,APP,save
from .replay_motion import build,tracks,distance,between
from .lineup_report import write_view


def calibration(data,d):
    scores={}
    cuts=set(d['cuts'])
    for kind in ('team','other','ball'):
        paths=tracks(data['tracking'],kind)
        for gap in (1,2,3,6,12):
            errors=[]
            for path in paths.values():
                for i,a in path.items():
                    j=i+gap+1
                    if j not in path or not d['live'][i]:continue
                    if any(k not in path or not d['live'][k] or k in cuts for k in range(i+1,j+1)):continue
                    k=i+1+gap//2
                    errors.append(distance(between(a,path[j],(k-i)/(j-i)),path[k]))
            if errors:scores[f'{kind}_{gap}']=dict(n=len(errors),p95_m=round(float(np.percentile(errors,95)),2))
    return scores


def browser_test(output,require_log=False):
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(output.as_uri(),wait_until='domcontentloaded')
        page.set_default_timeout(5000)
        assert not errors,errors
        assert page.evaluate("""()=>{
          const i=+Object.keys(motion.fills).find(i=>motion.fills[i].team.length)
          move(i)
          const original=JSON.stringify(tr.frames[i])
          const f=interpolated(i,0)
          const different=interpolated(i,.5)
          return !el('anchors').hidden && el('anchorText').textContent.includes('frames') && f.team.length>tr.frames[i].team.length && original===JSON.stringify(tr.frames[i])
            && JSON.stringify(f)!==JSON.stringify(different)
        }""")
        if require_log:
            assert page.evaluate("""()=>{
              const spans=motion.spans.filter(s=>s.method==='motion-supported colour')
              let checked=0
              for(const s of spans){
                const same=p=>p[0]===s.key[0]&&p[3]===s.key[1]
                const i=s.left,j=s.right
                for(const t of [i,j-1]){
                  const a=interpolated(t,0).team.find(same),b=interpolated(t+1,0).team.find(same)
                  if(!a||!b||Math.min(a[4]||1,b[4]||1)>=.82)continue
                  const m=interpolated(t,.5).team.find(same)
                  if(!m||Math.hypot(m[1]-(a[1]+b[1])/2,m[2]-(a[2]+b[2])/2)>.001)return false
                  checked++
                }
              }
              return checked>0
            }""")
            fade=page.evaluate("""()=>{
              let exits=0,entries=0,peak=0
              for(let i=0;i<tr.frames.length-1;i++){
                if(breaks.has(i+1))continue
                const a=interpolated(i,0),b=interpolated(i,.5),c=interpolated(i+1,0)
                for(const key of ['team','other']){
                  const id=p=>key==='team'?p[0]+'-'+p[3]:p[2]
                  const ids=new Set(c[key].map(id))
                  for(const [j,p] of a[key].entries()){
                    if(ids.has(id(p)))continue
                    if(key==='team'&&c.team.some(q=>q[0]===p[0]&&replayLinks.has([i+1,p[0],p[3],q[3]].join('/')))){
                      if(b.team.filter(q=>q[0]===p[0]).length!==1||(b.team.entering||[]).some(q=>q[0]===p[0]))
                        throw Error('Duplicate supported join')
                      continue
                    }
                    if(key==='team'&&c.team.some(q=>q[0]===p[0])){
                      if((b.team.entering||[]).some(q=>q[0]===p[0])||b.team[j].opacity!==0)
                        throw Error('A broken role link must fade out before reappearing')
                      continue
                    }
                    exits++
                    peak=Math.max(peak,Math.abs((p.opacity??1)*.5-b[key][j].opacity))
                  }
                  for(const p of b[key].entering||[]){
                    entries++
                    const end=c[key].find(q=>id(q)===id(p))
                    peak=Math.max(peak,Math.abs((end.opacity??1)*.5-p.opacity))
                  }
                }
              }
              return {entries,exits,peak}
            }""")
            print('Playback fade check',fade,flush=True)
            assert fade['entries'] and fade['exits'] and fade['peak']<.001
            assert page.evaluate("""()=>{
                for(const method of ['camera at feet','camera-checked path']){
                  const s=motion.spans.find(x=>x.method===method)
                  const i=s.left===s.right?s.left:s.left+1
                  move(i)
                  if(tr.frames[i].ball||!interpolated(i,0).ball||!el('gapCount').textContent.includes('estimated ball'))return false
                  el('smooth').click()
                  if(interpolated(i,0).ball)return false
                  el('smooth').click()
                }
                const j=+Object.keys(motion.ball_conflicts)[0]
                move(j)
                if(!el('anchorText').textContent.includes('isolated radar jump')||interpolated(j,0).ball===tr.frames[j].ball)return false
                el('smooth').click()
                const restored=interpolated(j,0).ball===tr.frames[j].ball
                el('smooth').click()
                return restored
            }""")
            assert page.locator('#playerLog').is_visible()
            assert page.evaluate("""()=>{
                const idx=data.player_log.players.findIndex(p=>p.position_review?.bridges?.length)
                const pick=el('logPlayer')
                pick.selectedIndex=idx
                pick.onchange()
                const pos=data.player_log.players[idx].position_review
                if(el('cameraBridges').hidden||el('bridgePick').options.length!==pos.bridges.length)return false
                for(const [j,w] of pos.bridges.entries()){
                  el('bridgePick').selectedIndex=j
                  el('bridgePick').onchange()
                  const f=interpolated(index,0)
                  const rows=f.team.filter(p=>p[0]===pos.symbol)
                  if(index!==w.first+1||rows.length!==1||rows[0][1]!==w.points[0][0]||f.team.length>11)return false
                  if(el('logState').textContent!=='Camera estimate only'||!el('bridgeInfo').textContent.includes('No action credit'))return false
                  el('smooth').click()
                  if(interpolated(index,0).team.some(p=>p[0]===pos.symbol))return false
                  el('smooth').click()
                }
                return true
            }""")
            page.click('#bridgePlay')
            page.wait_for_function('()=>!timer')
            assert page.evaluate("index>=data.player_log.players[el('logPlayer').selectedIndex].position_review.bridges.at(-1).last")
            for label in ('Moved together','Gained separation','Closed on opponent'):
                idx=page.evaluate("label=>data.player_log.players.findIndex(p=>p.position_review?.clips.some(w=>w.pair?.kind===label))",label)
                page.select_option('#logPlayer',index=idx)
                page.select_option('#logKind',value=label)
                page.click('#logPlay')
                page.wait_for_function('()=>!timer')
                assert page.evaluate("""()=>{
                  const pos=data.player_log.players[el('logPlayer').selectedIndex].position_review
                  const w=pos.clips[+el('logClip').value]
                  return index===w.last&&logOpponent===w.pair.opponent&&logSymbol===pos.symbol
                   &&el('logContext').textContent.includes('same opponent')
                }""")
                if label=='Gained separation':
                    page.locator('#pitch').screenshot(path=str(LAB/'pair-movement.png'))
            assert page.locator('#ballReview').is_visible()
            assert page.locator('#lanePanel').is_visible()
            page.select_option('#laneKind',value='One visible screen')
            assert page.evaluate('index===data.player_log.lanes.routes.find(r=>r.kind==="One visible screen").last')
            page.locator('#pitch').screenshot(path=str(LAB/'lane-route.png'))
            page.click('#lanePlay')
            page.wait_for_function('()=>!timer')
            page.select_option('#logPlayer',index=page.evaluate("""()=>{
                const uid=data.player_log.lanes.routes.find(r=>r.screen_uid).screen_uid
                return data.player_log.players.findIndex(p=>p.uid===uid)
            }"""))
            page.click('#logRoutes')
            assert 'Screen candidate' in page.locator('#laneEvidence').inner_text() or 'Target candidate' in page.locator('#laneEvidence').inner_text()
            page.select_option('#laneKind',value='Visible space')
            assert 'Visible space' in page.locator('#laneEvidence').inner_text()
            page.click('#laneClear')
            page.select_option('#logPlayer',index=page.evaluate('data.player_log.players.findIndex(p=>p.events.length)'))
            assert page.locator('#exchangeReview').is_visible()
            for group in ('new','same','camera','approach'):
                page.select_option('#exchangeType',value=group)
                assert page.locator('#exchangePick option').count()
                assert page.locator('#exchangeReason').inner_text()
            page.select_option('#exchangePick',index=1)
            page.locator('#exchangeButtons button').first.click()
            page.wait_for_function('()=>!timer')
            assert page.evaluate('index===data.exchange_review.approaches[1].last')
            page.locator('#exchangeReview').screenshot(path=str(LAB/'approach-review.png'))
            page.select_option('#exchangePick',index=page.evaluate('data.exchange_review.approaches.findIndex(p=>p.collection?.switch===3890)'))
            assert 'Possible radar to camera continuation' in page.locator('#exchangeLinks').inner_text()
            page.get_by_role('button',name='Track switch',exact=False).click()
            assert page.evaluate('index')==3890
            page.get_by_role('button',name='Collection ·',exact=False).click()
            assert page.evaluate('index')==3899
            page.select_option('#exchangeType',value='brief')
            page.select_option('#exchangePick',index=page.evaluate('data.exchange_review.interruptions.findIndex(p=>p.contacts.includes(4033))'))
            assert page.evaluate('index')==4033
            assert 'No turnover counted' in page.locator('#exchangeLinks').inner_text()
            page.locator('#exchangeButtons button').last.click()
            assert page.evaluate('index')==4040
            page.select_option('#exchangeType',value='camera')
            page.locator('#exchangeButtons button').last.click()
            assert page.evaluate('index===data.exchange_review.episodes.find(e=>e.event!=null).last')
            page.locator('#exchangeReview').screenshot(path=str(LAB/'exchange-review.png'))
            for state in ('motion_AWAY','motion_HOME','travel','crowded','HOME','AWAY','unseen'):
                page.select_option('#ballFilter',value=state)
                page.locator('#ballForward').click()
                assert page.evaluate("""k=>data.ball_timeline.intervals.some(([a,b,s])=>a===index&&s===k)""",state)
                page.locator('#ballBack').click()
                assert page.evaluate("""k=>data.ball_timeline.intervals.some(([a,b,s])=>a===index&&s===k)""",state)
                if state=='travel':
                    page.locator('#ballReview').screenshot(path=str(LAB/'ball-timeline.png'))
                    page.locator('#ballReplay').click()
                    page.wait_for_function('()=>!timer',timeout=8000)
        if page.locator('#playerLog').is_visible():
            assert page.locator('#logPlayer option').count()==22
            button=page.locator('#logActions button').first
            frame=int(button.get_attribute('data-frame'))
            button.click()
            assert page.evaluate('index')==frame
            page.locator('#playerLog').screenshot(path=str(LAB/'player-log.png'))
            for idx in range(22):
                page.select_option('#logPlayer',index=idx)
                assert page.evaluate("el('logActions').children.length===data.player_log.players[el('logPlayer').selectedIndex].events.length")
                state=None
                if page.locator('#logNext').is_enabled():
                    page.locator('#logNext').click()
                    state=page.locator('#logState').inner_text()
                    assert 'Candidate' in state or state=='Position only'
                if page.locator('#logMotion').is_visible():
                    if page.locator('#logKind option').count()>1:
                        page.select_option('#logKind',index=1)
                        page.locator('#logPlay').click()
                        page.wait_for_function('()=>!timer')
                        assert page.evaluate("""()=>{
                          const p=data.player_log.players[el('logPlayer').selectedIndex].position_review
                          return index===p.clips[+el('logClip').value].last && logSymbol===p.symbol
                        }""")
                    if page.locator('#logKind').input_value()=='changes':
                        assert page.locator('#logNearby button').count()>0
                        page.locator('#logNearby button').last.click()
                        page.wait_for_function('()=>!timer')
                        assert page.evaluate("""()=>{
                          const p=data.player_log.players[el('logPlayer').selectedIndex].position_review
                          const w=p.clips[+el('logClip').value]
                          return index===Math.max(w.last,w.changes.at(-1).last)
                        }""")
                    if state=='Position only':
                        page.locator('#playerLog').screenshot(path=str(LAB/'keeper-log.png'))
            page.select_option('#logPlayer',index=0)
            assert page.locator('#logSummary').inner_text()
            assert page.evaluate("el('logNext').disabled===!(data.player_log.players[0].observed_samples||data.player_log.players[0].position_review?.samples)")
        page.locator('#smooth').uncheck()
        assert page.evaluate('interpolated(index,.5)===tr.frames[index] && el("anchors").hidden')
        page.locator('#smooth').check()
        page.evaluate('move(100)')
        page.locator('#play').click()
        page.wait_for_function('()=>index>103')
        page.locator('#play').click()
        assert page.evaluate('timer===0')
        page.evaluate('replaySpan({start:200,end:205})')
        page.wait_for_function('()=>index===205 && !timer')
        assert not errors,errors
        browser.close()


def run():
    name='radar-resume' if '--resume' in sys.argv else 'radar-worker'
    root=LAB/name/json.loads((LAB/(name+'.json')).read_text())['run_id']
    data=json.JSONDecoder().raw_decode((root/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    d=json.loads((root/'camera-control.json').read_text())
    motion=build(data,d)
    if data.get('motion',{}).get('schema')==motion['schema']:
        assert json.loads(json.dumps(motion))==data['motion']
    data['motion']=motion
    output=LAB/'clubs-motion.html'
    write_view(data,output)
    scores=calibration(data,d)
    print(scores, motion['counts'],flush=True)
    browser_test(output)
    save(LAB/'clubs-motion.json',dict(run=name,fixture=data['match_id'],masked=scores,
        estimates=motion['counts'],browser='passed',method='Midpoint relative to visible radar, same fixture'))


if __name__=='__main__':run()

