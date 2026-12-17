"""Exercise active fixtures, camera geometry, frame playback and local media sync."""
from pathlib import Path
import tempfile
import subprocess
import numpy as np
from .check_crossing_browser import sync_playwright
from .state_geometry import Pose


def run():
    base = Path('siege-studio/dist/data/scouting-evidence').resolve()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        film = Path(tmp)/'clock.mp4'
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=blue:s=640x360:r=30',
                        '-t','12','-pix_fmt','yuv420p',str(film)],check=True)
        browser = pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        from .fixture_trials import ACTIVE
        for fixture,_,_,_ in ACTIVE.values():
            folder = base/str(fixture)
            page = browser.new_page(viewport=dict(width=1360,height=1120))
            errors = []
            page.on('pageerror',lambda e: errors.append(str(e)))
            for side in ('home','away'):
                page.goto((folder/(side+'.html')).as_uri())
                page.wait_for_url('**/index.html#'+side)
                assert page.locator('#roster option').count()==11
                assert page.input_value('#query') in page.locator('#clubstats').inner_text()
            player = next(folder.glob('player-*.html'))
            page.goto(player.as_uri())
            page.wait_for_url('**/index.html#u*')
            assert not errors, errors
            assert page.input_value('#roster') == player.stem.split('-')[1]
            page.fill('#query','NO_SUCH_NAME')
            assert page.locator('#stats').inner_text() == ''
            page.fill('#query','')
            assert page.locator('#roster option').count() == 22
            linked=page.evaluate("""()=>{
              const old=$('roster').value
              for (const id of Object.keys(data.lobby)){
                $('roster').value=id;profile()
                if ($('lobby').querySelectorAll('a').length!==2) throw Error('lobby links')
              }
              $('roster').value=old;profile()
              return Object.keys(data.lobby).length
            }""")
            assert linked>={1664581:11,1654206:10}.get(fixture,0)
            page.evaluate("""()=>{
              if (!$('contextType').options.length) throw Error('missing positioning windows')
              for (const opt of $('contextType').options){
                $('contextType').value=opt.value;$('contextType').onchange()
                const r=data.actions.context.cases[Number($('contextCase').value)]
                $('reviewContext').click();pause()
                if (selectedAction.slot!==r.slot || t!==r.start-12 ||
                    $('contextRows').children.length!==3 || selectedAction.target!==r.carrier)
                  throw Error('wrong positioning window')
              }
            }""")
            page.evaluate("""()=>{
              const old=$('roster').value
              if (!data.nameplates?.complete || data.nameplates.publication!==false) throw Error('missing identity scan')
              const leads=data.nameplates.controller_leads
              if (!leads.length)throw Error('missing controller evidence')
              for (const id of new Set(leads.map(x=>x.uid))){
                $('roster').value=String(id);profile()
                if ($('controllerPanel').hidden)throw Error('missing marker leads')
                for (const opt of $('controllerFilter').options){
                  $('controllerFilter').value=opt.value;$('controllerFilter').onchange()
                  $('reviewController').click();pause()
                  if (selectedAction.uid!==id || t!==selectedAction.start || !$('cue').textContent.includes('No named credit'))throw Error('marker interval')
                }
              }
              for(const s of leads){
                if(s.training.some(t=>t>=s.start-60&&t<s.end+60))throw Error('local name leakage')
                if(data.nameplates.comparison[s.uid].disagreed)throw Error('disputed colour')
              }
              for (const id of new Set(data.nameplates.intervals.map(x=>x.uid))){
                $('roster').value=String(id);profile()
                const buttons=$('identityLinks').querySelectorAll('button')
                if(buttons.length!==data.nameplates.intervals.filter(x=>x.uid===id).length)throw Error('wrong identity links')
                for(const button of buttons){
                  button.click();pause()
                  if (selectedAction.uid!==id || t!==selectedAction.start || !$('cue').textContent.includes('No action credited')) throw Error('wrong interval')
                }
              }
              $('roster').value=old;profile();choose()
            }""")
            page.evaluate("""()=>{
              const p=data.players.find(p=>$('roster').value===String(p.uid))
              for (const h of Object.values(data.histories)) if (h.fixtures.includes(data.id)) throw Error('fixture leakage')
              if (!$('prior').textContent.includes(p.username)) throw Error('profile mismatch')
              if ($('compareRole').options.length>1){
                $('compareRole').selectedIndex=1;compareHistory()
                if ($('prior').querySelectorAll('p').length!==2) throw Error('comparison missing')
                $('compareRole').selectedIndex=0;compareHistory()
              }
            }""")
            assert page.locator('#actions option').count() > 0
            page.locator('#analysisTools > summary').click()
            page.click('#watchContact')
            page.evaluate("pause();seek(selectedAction.received)")
            assert 'ball detections at 30 Hz' in page.locator('#cue').inner_text()
            page.locator('#responsePanel summary').click()
            if page.locator('#responses option').count():
                page.click('#watchResponse')
                page.evaluate("pause();seek(selectedAction.received)")
                assert 'Recovery' in page.locator('#cue').inner_text()
            else:
                assert page.is_disabled('#watchResponse')
            page.locator('#responsePanel summary').click()
            page.click('#watchAction')
            page.evaluate("pause();seek(selectedAction.received)")
            assert 'Candidate' in page.locator('#cue').inner_text()
            page.click('#watchMovement')
            page.evaluate("pause();seek(selectedAction.start+6)")
            assert 'in gold' in page.locator('#cue').inner_text()
            page.get_by_text('Unresolved changes of side',exact=True).click()
            page.click('#watchGap')
            page.evaluate("pause();seek(selectedAction.received)")
            assert 'No turnover assigned' in page.locator('#cue').inner_text()
            page.get_by_text('Unresolved changes of side',exact=True).click()
            page.evaluate('choose()')
            page.locator('#reviewBox summary').click()
            page.select_option('#interval',index=0)
            page.select_option('#mintClub',index=1)
            page.fill('#mappingProof','Synthetic browser test only')
            page.fill('#reviewer','Integration test')
            for idx in (1,2):
                page.select_option('#actor',index=idx)
                page.fill('#justification','Synthetic correction')
                page.click('#saveReview')
            page.fill('#justification','Reverse synthetic correction')
            page.click('#undoReview')
            page.select_option('#outcome','loss')
            page.fill('#justification','Synthetic outcome')
            page.click('#saveOutcome')
            with page.expect_download() as downloaded:
                page.click('#exportReview')
            import json
            from .scouting_annotations import publish_review
            from .scouting_audit import DB,TRIALS
            record=json.loads(downloaded.value.path().read_bytes())
            source=next(p.parent for p in TRIALS.glob('*/manifest.json')
                        if json.loads(p.read_bytes())['fixture']==fixture)
            summary=publish_review(DB,source,record,Path(tmp)/f'{fixture}.sqlite')
            first,second,undo=record['steps']
            assert summary[first['uid']]['starts']==[first['start']]
            assert summary[first['uid']]['reviewed']['losses']==1
            assert not summary[second['uid']]['starts']
            restored=browser.new_page()
            restored.goto((folder/'index.html').as_uri())
            restored.set_input_files('#resumeReview',str(downloaded.value.path()))
            restored.wait_for_function("document.getElementById('reviewNote').textContent.startsWith('Restored')")
            restored.select_option('#roster',str(first['uid']))
            assert '100.0 per 100' in restored.locator('#draftHistory').inner_text()
            restored.close()
            original=page.input_value('#roster')
            for uid,expected in [(first['uid'],1),(second['uid'],0)]:
                page.select_option('#roster',str(uid))
                assert page.locator('#draftHistory button').count()==expected
            page.select_option('#roster',original)
            page.locator('#reviewBox summary').click()
            assert not errors, errors
            page.screenshot(path=str(Path('siege-studio/validation')/f'scout-{fixture}.png'),full_page=True)
            result = page.evaluate("""()=>{
              const original=JSON.stringify(F)
              for(const {i,players,ball} of resets){
                const a=F[i-1],b=F[i],link=b.reset_link
                draw(i-.4)
                if(!$('status').textContent.includes(players+'/22 player paths linked'))throw Error('reset status')
                if(!link)continue
                for(const side of ['team','other']){
                  const used=new Set()
                  link[side].forEach((k,j)=>{
                    if(k<0)return
                    if(used.has(k))throw Error('duplicate link')
                    used.add(k)
                    for(let n=1;n<5;n++){
                      const p=sample(i-1+n/5)[side][j]
                      if(p[3]!==6)throw Error('unlabelled reset estimate')
                      for(const axis of [1,2]){
                        const target=(a[side][j][axis]*(5-n)+b[side][k][axis]*n)/5
                        if(Math.abs(target-p[axis])>1e-6)throw Error('wrong player link')
                      }
                    }
                  })
                }
                if(link.ball){
                  const p=sample(i-.5).ball
                  if(p[2]!==6||[0,1].some(k=>Math.abs(p[k]-(a.ball[k]+b.ball[k])/2)>1e-6))throw Error('wrong ball link')
                }
              }
              const intervals=new Set()
              for(const [index,g] of gaps.entries()){
                $('gaps').selectedIndex=index
                $('inspect').click()
                if(+$('seek').value!==g.i)throw Error('wrong interval')
                for(let i=g.i;i<g.end;i++){
                  if(intervals.has(i)||aftermath.has(i)!==g.after||g.ball!==(F[i].ball[2]===7))throw Error('bad interval')
                  intervals.add(i)
                }
              }
              F.forEach((f,i)=>{
                const weak=f.live&&(f.ball[2]===7||[...f.team,...f.other].some(p=>p[3]===7))
                if(intervals.has(i)!==Boolean(weak))throw Error('missing gap')
              })
              let live=0,poses=0,check=[]
              for(let i=0;i<F.length;i++){
                draw(i)
                if(!F[i].live){if(camera(i))throw Error('inactive camera');continue}
                for(let k=0;k<5;k++){
                  const t=Math.min(end,i+k/5),f=sample(t)
                  if(f.team.length!==11||f.other.length!==11||!f.ball)throw Error('gap '+i)
                  live++
                }
                const c=camera(i)
                if(!c)continue
                if(poses++%60===0){
                  const [x,y]=F[i].camera_pose
                  check.push([F[i].camera_pose,lens,ratio,c.corners,c.project([x+3,y-2,4])])
                }
              }
              if(original!==JSON.stringify(F))throw Error('mutation')
              if(quality.live*5!==live||quality.complete!==quality.live-intervals.size||!$('coverage').textContent.includes(rate(quality.complete)))throw Error('coverage mismatch')
              for(const e of data.events){
                const weak=Math.max(...F.slice(e.i,e.i+2*H+1).map(f=>[...f.team,...f.other].filter(p=>p[3]===7).length))
                if(weak!==e.weakest)throw Error('incorrect sequence context')
              }
              if(data.sensor_mode==='radar'){
                if(poses||data.goals.length||data.flights.length||!$('fixture').textContent.includes('Radar only'))
                  throw Error('unsupported camera evidence')
              }else if(data.sensor_mode==='camera_radar'){
                if(!poses||!$('fixture').textContent.includes('Camera and radar'))throw Error('missing camera evidence')
                if(data.goals.length||data.scoreboard.length!==m.home_score+m.away_score)throw Error('unverified crossing')
              }else if(data.goals.length!==m.home_score+m.away_score)throw Error('goal count')
              if(data.throws.length!==F.filter((f,i)=>f.throw_stage==='holding'&&F[i+1]?.throw_stage==='released').length)throw Error('throw count')
              for(const e of data.throws){
                $('events').selectedIndex=sequences.indexOf(e)
                choose()
                if(t!==e.i||!$('cue').textContent.includes('Throw-in'))throw Error('throw selection')
                for(let j=0;j<5;j++){
                  const p=sample(t+j/5).throw_pixel
                  if(!p||!p.every(Number.isFinite))throw Error('throw sync')
                }
              }
              if(data.flights.length!==F.filter((f,i)=>(f.flight3d?.pan||f.flight3d?.deflection||f.flight3d?.aerial_touch)&&f.flight3d.anchors[0]===i).length)throw Error('flight count')
              for(const flight of data.flights){
                if(data.events.some(e=>e.i<=flight.end&&e.i+2*H>=flight.i))throw Error('duplicate flight')
                $('events').selectedIndex=sequences.indexOf(flight)
                choose()
                if(t!==flight.i||!$('cue').textContent.includes('estimated peak'))throw Error('flight selection')
                $('auto').checked=true
                for(let k=flight.i*5;k<=flight.end*5;k++){
                  draw(k/5)
                  if(!camera(k/5)||!Number.isFinite(sample(k/5).flight3d.z))throw Error('missing flight')
                }
              }
              if([1654168,1654206].includes(data.id)&&data.scoreboard.length!==m.home_score+m.away_score)throw Error('scoreboard count')
              for(const change of data.scoreboard){
                $('events').selectedIndex=sequences.indexOf(change)
                choose()
                if(t!==change.i||!$('cue').textContent.includes('Scoreboard · '+change.display))throw Error('scoreboard selection')
              }
              for(const goal of data.goals){
                $('events').selectedIndex=sequences.indexOf(goal)
                choose()
                if(t!==goal.i||!$('cue').textContent.includes(goal.score))throw Error('goal selection')
                $('auto').checked=true
                draw(t+2)
                if(!$('status').textContent.includes('After goal'))throw Error('goal aftermath')
              }
              $('events').selectedIndex=0
              choose()
              return {live,poses,check}
            }""")
            for (x,y,s,sigma),lens,ratio,corners,pixel in result.pop('check'):
                pose = Pose(np.array([x,y]),s,lens,ratio,sigma)
                np.testing.assert_allclose(corners,pose.ground([[0,0],[960,0],[960,540],[0,540]]))
                np.testing.assert_allclose(pixel,pose.project([x+3,y-2,4]))
            page.get_by_text('Video sync and coaching overlays',exact=True).click()
            page.evaluate("()=>{$('offset').value=4-t/H}")
            page.set_input_files('#file',film)
            page.wait_for_function('attached && !V.seeking')
            page.evaluate("()=>{play()}")
            page.wait_for_function('V.currentTime>4.5')
            delta = page.evaluate('()=>{pause();return Math.abs(t/H+offset()-V.currentTime)}')
            assert delta < .15, delta
            page.evaluate("""()=>{
              if(data.sensor_mode==='radar'){
                if(camera(t)||F.some(f=>f.camera_pose))throw Error('unexpected pose')
                return
              }
              const i=F.findIndex(f=>f.camera_pose&&f.live)
              $('offset').value=2-i/H;seek(i)
              const rect=M.getBoundingClientRect(),[x,y]=F[i].camera_pose
              for(const dx of [0,2])M.onclick({clientX:rect.left+(x+4+dx)*rect.width/113,clientY:rect.top+(y+4)*rect.height/76})
              const pixels=O.getContext('2d').getImageData(0,0,960,540).data
              if(marks.length!==1||!pixels.some((x,j)=>j%4===0&&x===255&&pixels[j+1]===211))throw Error('overlay')
              seek(F.findIndex(f=>!f.live))
              if(O.getContext('2d').getImageData(0,0,960,540).data.some(x=>x))throw Error('stale overlay')
            }""")
            assert not errors, errors
            print(fixture,result,'sync delta',delta)
            page.close()
        browser.close()


if __name__ == '__main__':
    run()
