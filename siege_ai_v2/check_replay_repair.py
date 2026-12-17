"""Audit what actually reaches the pitch, including weak markers and false reappearances."""
import json,sys
from collections import Counter
from .baseline import LAB,APP,save
from .check_trajectory import sources,trial,measure
from .lineup_report import write_view
from .replay_repair import repair


def inspect(path):
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        page.set_default_timeout(12000)
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(path.as_uri())
        report=page.evaluate("""()=>{
          const roles=Object.fromEntries(slots.filter(s=>s.symbol>0).map(s=>[s.symbol,
            {role:s.role,dim:0,duplicates:0,blink:0,stalled:0,steps:0}]))
          let checked=0
          for(let t=0;t<tr.frames.length-1;t++){
            if(breaks.has(t+1))continue
            const left=interpolated(t,0).team,right=interpolated(t+1,0).team
            const mid=interpolated(t,.5).team
            const drawn=mid.concat(mid.entering||[])
            for(const p of left){
              const k=p[0],r=roles[k],q=right.find(v=>v[0]===k)
              if(!r||!q)continue
              const between=drawn.filter(x=>x[0]===k)
              if(between.length>1)r.duplicates++
              if(!between.length)r.blink++
              if(between.some(x=>x.opacity<.99))r.dim++
              if(between.length===1&&between[0][1]===p[1]&&between[0][2]===p[2]&&
                 (p[1]!==q[1]||p[2]!==q[2]))r.stalled++
              r.steps++
            }
          }
          for(const [t,replacements] of Object.entries(motion.replacements||{})){
            for(const [k,x,y] of replacements){
              const before=tr.frames[t].team.find(q=>q[0]===k)
              const after=interpolated(+t,0).team.filter(q=>q[0]===k)
              if(!before||after.length!==1||after[0][1]!==x||after[0][2]!==y||before[1]===x&&before[2]===y)
                throw Error('Incorrect replacement')
              checked++
            }
          }
          return {roles,checked}
        }""")
        if report['checked']:
            page.select_option('#checkRole',value='changed')
            page.evaluate("()=>{focus=6;move(1499)}")
            assert 'Motion estimate shown' in page.inner_text('#readout')
            assert page.evaluate("interpolated(1499,0).team.find(q=>q[0]===6)[2]===48.5")
            page.uncheck('#smooth')
            assert page.evaluate("interpolated(1499,0).team.find(q=>q[0]===6)[2]===41")
            page.check('#smooth')
            page.evaluate("()=>{move(1495);animate(1504,1)}")
            page.wait_for_function('()=>index===1504&&!timer')
        assert not errors,errors
        browser.close()
        return report


def run():
    data,d,obs=sources()
    tr=data['tracking']
    m,_=trial(data,d,obs)
    data['motion']=m
    before=measure(data,d,m)
    path=LAB/'replay-repair.html'
    write_view(data,path)
    old=inspect(path)
    ledger=json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    repair(tr,d,obs,m,blocked)
    assert ledger==json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    from .desktop_motion import save_cache
    src=APP/'dist/runs/auto_1658021_atlantico_cf_vs_siege_at_4970/match_analysis.json'
    cache=save_cache(src,data,m,LAB/'playback-cache')
    assert cache['spans']
    after=measure(data,d,m)
    write_view(data,path)
    new=inspect(path)
    assert new['checked']==sum(map(len,m['replacements'].values()))
    assert not any(v['duplicates'] or v['blink'] for v in new['roles'].values())
    assert sum(v['stalled'] for v in new['roles'].values())<100
    for count,summary in [(before,old),(after,new)]:
        print(sum(map(Counter,count.values()),Counter()),summary['checked'],flush=True)
        print(sum((Counter({k:v for k,v in r.items() if k!='role'}) for r in summary['roles'].values()),Counter()),flush=True)
    save(LAB/'replay-repair.json',dict(before=before,after=after,original=old,revised=new,
         corrections=m['replacements'],fixture=data['match_id'],scope='experimental replay only'))


if __name__=='__main__':run()
