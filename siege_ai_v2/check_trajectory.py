"""Paired offline trial. No writes to the original run or player data."""
import json,sys
from collections import Counter
import numpy as np
from .baseline import LAB,APP,save,digest
from .adapt_temporal import ADAPTED
from .check_paired_radar import fixture
from .radar_observations import read
from .replay_motion import build,distance
from .trajectory import proposals,merge
from .check_continuity import gaps
from .lineup_report import write_view


def sources():
    data,d=fixture()
    obs=read(LAB/'paired-radar.npz',data,d)
    with np.load(LAB/'radar-motion-2-12.npz',allow_pickle=False) as z:
        assert str(z['model'])==digest(ADAPTED) and str(z['vod'])==data['vod']
        assert z['start']==data['tracking']['start'] and z['hz']==12
        ar=z['points']
        off=z['offsets']
    temp=[ar[i:j] for i,j in zip(off,off[1:])]
    # Two staggered 12 Hz decodes. Adjacent reads may use the same video
    # frame, so agreement across them is never independent identity evidence.
    return data,d,[p for pair in zip(obs,temp,strict=True) for p in pair]


def trial(data,d,obs):
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    tr=data['tracking']
    m=build(data,d)
    before=json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    windows=proposals(tr,obs,d,m,blocked)
    kept=merge(tr,m,windows)
    assert before==json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    assert not m['analysis_eligible']
    return m,kept


def measure(data,d,m):
    tr=data['tracking']
    result={}
    for s in tr['slots']:
        k=s['symbol']
        obs={i for i,f in enumerate(tr['frames']) if any(p[0]==k for p in f['team'])}
        filled={int(i) for i,f in m['fills'].items() if any(p[0]==k for p in f['team'])}
        assert not obs & filled
        result[s['role']]=gaps(obs|filled,d['live'],set(m['boundaries']),tr['fps'])
    return result


def browser(output):
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(output.as_uri(),wait_until='domcontentloaded')
        page.set_default_timeout(12000)
        assert not errors,errors
        stats=page.evaluate("""()=>{
          const counts={samples:0,duplicated:0,missing:0,dim:0,joins:0}
          for(const s of motion.spans.filter(s=>s.method==='paired radar')){
            const k=s.key[0]
            if(s.end_segment!==s.key[1])counts.joins++
            for(let t=s.left;t<s.right;t++){
              for(const alpha of [0,.2,.4,.6,.8]){
                const f=interpolated(t,alpha)
                const all=f.team.concat(f.team.entering||[]).filter(p=>p[0]===k)
                counts.samples++
                if(!all.length)counts.missing++
                if(all.length>1)counts.duplicated++
                if(alpha&&t>s.left&&t<s.right-1&&all.some(p=>p.opacity<.995))counts.dim++
              }
            }
          }
          return counts
        }""")
        print(stats,flush=True)
        assert stats['samples'] and stats['joins'] and not stats['missing'] and not stats['duplicated']
        for k,a,b in [(6,911,957),(4,4536,4565)]:
            page.evaluate('([k,a,b])=>{focus=k;move(a);animate(b,1)}',[k,a,b])
            page.wait_for_function('b=>index===b&&!timer',arg=b)
            page.evaluate('i=>move(i)',(a+b)//2)
            assert 'Estimated position' in page.inner_text('#readout')
            page.uncheck('#smooth')
            assert page.evaluate('interpolated(index,0)===tr.frames[index]')
            page.check('#smooth')
        assert page.is_visible('#trajectoryTools')
        page.select_option('#checkRole',value='6')
        assert page.evaluate('focus===6 && index===911')
        page.click('#comparePath')
        assert not page.is_checked('#smooth')
        page.click('#reviewPath')
        assert page.is_checked('#smooth')
        page.select_option('#checkRole',value='issues')
        assert page.evaluate('!timer')
        page.evaluate('()=>{focus=11;move(3313)}')
        assert 'Conflicting marker' in page.inner_text('#readout')
        assert '7.15 m' in page.locator('#anchorText').text_content()
        assert not errors,errors
        browser.close()
        return stats


def run():
    data,d,obs=sources()
    m,windows=trial(data,d,obs)
    result=measure(data,d,m)
    print(sum(map(Counter,result.values()),Counter()),flush=True)
    data['motion']=m
    out=LAB/'trajectory-review.html'
    write_view(data,out)
    stats=browser(out)
    save(LAB/'trajectory-trial.json',dict(roles=result,windows=len(windows),browser=stats,track_key=data['track_key'],
        conflict_frames=len(m['marker_conflicts']),scope='Isolated playback candidates only. Includes training half. Positions and names unverified.'))


if __name__=='__main__':run()
