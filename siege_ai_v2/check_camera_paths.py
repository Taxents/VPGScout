"""Playback regression on two tracking passes and actual half boundaries."""
import json,sys
from collections import Counter
from .baseline import LAB,APP,save
from .check_trajectory import sources,trial,measure
from .replay_repair import repair
from .desktop_motion import save_cache
from .cross_view_motion import add_camera
from .lineup_report import write_view


def browser(path,start,at,end):
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        page.set_default_timeout(12000)
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(path.as_uri())
        page.select_option('#checkRole',value='camera')
        result=page.evaluate("""()=>{
          const report={steps:0,camera:0,unmarked:0,estimated:0,changed:0,windows:0}
          for(const s of motion.spans.filter(x=>x.method==='camera marker path')){
            report.windows++
            const k=s.key[0]
            if(s.end_segment!==s.key[1])report.changed++
            for(let t=s.left;t<s.right;t++){
              if(breaks.has(t+1))throw Error('Cut')
              if(t>s.left){
                if(tr.frames[t].team.some(p=>p[0]===k))throw Error('Existing sighting')
                if(s.marked.includes(t))report.camera++
                else if(s.ticks.includes(t))report.unmarked++
                else report.estimated++
              }
              for(const alpha of [0,.25,.5,.75]){
                const f=interpolated(t,alpha)
                const all=f.team.concat(f.team.entering||[]).filter(p=>p[0]===k)
                if(all.length!==1||!Number.isFinite(all[0][1]+all[0][2]))throw Error('Missing or duplicated marker '+t)
                report.steps++
              }
            }
          }
          return report
        }""")
        assert result['changed'] and result['camera']
        page.evaluate('at=>{focus=6;move(at)}',at)
        assert 'Overhead colour' in page.inner_text('#detail')
        page.uncheck('#smooth')
        assert page.evaluate('at=>!interpolated(at,0).team.some(p=>p[0]===6)',at)
        page.check('#smooth')
        page.evaluate('([a,b])=>{move(a);animate(b,1)}',[start,end])
        page.wait_for_function('end=>index===end&&!timer',arg=end)
        assert not errors,errors
        browser.close()
        return result


def run(name="camera-paths"):
    data,d,obs=sources()
    tr=data['tracking']
    m,_=trial(data,d,obs)
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    repair(tr,d,obs,m,blocked)
    data['motion']=m
    before=measure(data,d,m)
    original=json.dumps([tr,data['player_log'],data['control']],sort_keys=True)
    added=add_camera(data,d,obs[::2],m,blocked)
    after=measure(data,d,m)
    assert original==json.dumps([tr,data['player_log'],data['control']],sort_keys=True)
    path=LAB/(name+'.html')
    write_view(data,path)
    src=APP/'dist/runs/auto_1658021_atlantico_cf_vs_siege_at_4970/match_analysis.json'
    cache=save_cache(src,data,m,LAB/name/'playback-cache')
    tests=dict(dual=browser(path,5074,5075,5090),
               automatic=browser(LAB/'cross-view-worker'/src.parent.name/'lineup.html',3553,3567,3588))
    print(tests,sum(map(Counter,after.values()),Counter()),flush=True)
    save(LAB/(name+'.json'),dict(before=before,after=after,windows=added,browser=tests,
        linked=sum('end_id' in x for x in cache['spans']),fixture=data['match_id']))


if __name__=='__main__':run('ball-motion' if '--ball' in sys.argv else 'camera-paths')
