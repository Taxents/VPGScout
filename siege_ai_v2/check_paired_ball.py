"""Local time-offset ball reconstruction and automatic replay verification."""
import json,sys
import numpy as np
from .baseline import LAB,APP,save
from .cross_view_motion import project_marks
from .check_trajectory import sources
from .paired_ball import candidates,supplement
from .replay_motion import build,distance
from .check_continuity import gaps


def verify_browser():
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    path=next((LAB/'ball-motion-worker').glob('auto_1658021_*/lineup.html'))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(path.as_uri())
        result=page.evaluate("""()=>{
          const samples=motion.spans.filter(s=>['camera and paired radar','camera and stable flight'].includes(s.method)).map(s=>s.left)
          const conflicts=Object.keys(motion.paired_ball_conflicts).map(Number)
          const ids=[...samples,...conflicts]
          for(const k of Object.keys(motion.withheld_ball_flashes)){
            if(interpolated(+k,0).ball)throw Error('Flash displayed')
          }
          if(!samples.length||new Set(ids).size!==ids.length)throw Error('Missing or duplicated evidence')
          for(const i of ids){
            const raw=tr.frames[i].ball
            if(Boolean(raw)!==conflicts.includes(i))throw Error('Overwrote observation')
            for(const a of [0,.25,.5,.75]){
              const p=interpolated(i,a).ball
              if(!p||!Number.isFinite(p[0]+p[1]))throw Error('Missing ball')
            }
            move(i)
            if(!el('anchorText').textContent.match(conflicts.includes(i)?/radar disagrees/:/adjacent radar|motion on both sides/))throw Error('No provenance')
          }
          el('smooth').click()
          for(const i of ids)if(interpolated(i,0).ball!==tr.frames[i].ball)throw Error('Changed raw')
          return {steps:ids.length*4,conflicts,extra:samples.length}
        }""")
        assert not errors,errors
        browser.close()
        return result


def run():
    data,d,obs=sources()
    rows=obs[::2]
    tr=data['tracking']
    m=build(data,d)
    raw={i:f['ball'] for i,f in enumerate(tr['frames']) if f['ball']}
    prior={i:p['ball'] for i,p in m['fills'].items() if p.get('ball')}
    masked=dict(tr,frames=[dict(f,ball=None) for f in tr['frames']])
    # At regular timestamps the geometry only sees opponent triangles.
    hidden=[r[r[:,3]>=180] if i%2 else r for i,r in enumerate(rows)]
    views={}
    project_marks(masked,d,hidden,ball_views=views)
    pred=candidates(dict(data,tracking=masked),d,hidden,views,m)
    errors={i:distance(raw[i],p) for i,p in pred.items() if i in raw}
    def stats(e):
        v=list(e.values())
        return dict(n=len(v),median=float(np.median(v)),p95=float(np.percentile(v,95)),
                    over2={i:round(x,3) for i,x in e.items() if x>2})
    original=json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    extra=supplement(data,d,rows,views,m)
    assert original==json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    assert not (set(extra)&(set(raw)|set(prior))) and not m['analysis_eligible']
    assert all(d['live'][i] and i not in m['boundaries'] for i in extra)
    def score(times):return gaps(times,d['live'],set(m['boundaries']),6)
    report=dict(match=data['match_id'],raw=len(raw),prior=len(prior),extra=len(extra),
                before=score(set(raw)|set(prior)),after=score(set(raw)|set(prior)|set(extra)),
                agreement=stats(errors),late=stats({i:v for i,v in errors.items() if i>data['projection']['fit']['last']}),
                disagreements=m['paired_ball_conflicts'],browser=verify_browser())
    report['hidden']=len(m['withheld_ball_flashes'])
    assert report['browser']['extra']==len(extra) and report['after']['interruptions']<report['before']['interruptions']
    print(report)
    save(LAB/'ball-motion-check.json',report)


if __name__=='__main__':run()

