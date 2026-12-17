"""Reconstruct the archived player log and inspect every runner selector."""
import sys
from siege_ai_v2.check_flight_radar import LAB,load
from siege_ai_v2.check_star_identity import page
from siege_ai_v2.runner_review import build
from siege_ai_v2.review_index import attach
from siege_ai_v2.lineup_report import write_view
from siege_ai_v2.radar_world import reconstruct
import json
from .position_review import build as add_positions
from .baseline import save

def check():
    a=page(LAB/'centre-review.html')
    _,d=load('icon')
    root=next((LAB/'icon-worker').glob('auto_165*/match_analysis.json')).parent
    log=json.loads((root/'match-evidence.json').read_text())
    r=reconstruct(a,d)
    review=build(r,a['control'],log,a)
    log['runner_review']=review
    old=a['player_log']
    add_positions(a,r,log)
    attach(a,log)
    new=json.loads(json.dumps(a['player_log']))
    assert all(new[key]==v for key,v in old.items() if key!='players')
    diff=[]
    for p,q in zip(old['players'],new['players'],strict=True):
     if p==q:continue
     before=p['position_review']['bridges']
     after=q['position_review']['bridges']
     diff.extend((p['uid'],v['first'],v['last']) for v in before if v not in after)
     p['position_review']['bridges']=after
     assert p==q
    assert diff==[(957057,1525,1529)]
    assert len(review['clips'])==85
    case=next(w for w in review['clips'] if w['first']==3640 and w['kind']=='Second player closed')
    assert (case['initial_uid'],case['final_uid'])==(859189,951118)
    assert (case['defender_closing_m'],case['runner_closing_m'])==(3.6,2.7)
    save(LAB/'runner-check.json',review)
    print(review['counts'],sum(w['ball_samples']==7 and w['closest_ball_m']>=5 for w in review['clips']))
    write_view(a,LAB/'runner-review.html')


def browser():
    from .check_crossing_browser import sync_playwright
    with sync_playwright() as pw:
        app=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=app.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto((LAB/'runner-review.html').as_uri())
        report=page.evaluate("""()=>{
          const kind=el('runnerKind'),pick=el('runnerPick'),log=el('logPlayer')
          const rows=data.player_log.runners.clips
          if(pick.length!==rows.length)throw Error('Missing runs')
          let seeks=0,players=0
          for(const [j,w] of rows.entries()){
            pick.selectedIndex=j;pick.onchange()
            if(index!==w.first||!el('runnerNote').textContent.includes('fault'))throw Error('No evidence')
            for(let t=w.first;t<=w.last;t++){
              move(t);draw(.5);seeks++
            }
          }
          kind.value='Nearest player changed';kind.onchange()
          if(pick.length!==5)throw Error('Incorrect changes')
          el('runnerPlay').click();stop()
          el('runnerClear').click()
          kind.value='Away from ball throughout';kind.onchange()
          if(pick.length!==39)throw Error('Unsupported distance')
          for(const [j,p] of data.player_log.players.entries()){
            log.selectedIndex=j;log.onchange()
            const linked=rows.filter(w=>p.uid&&[w.initial_uid,w.final_uid,w.runner_uid].includes(p.uid))
            if(el('logRuns').hidden!==!linked.length)throw Error('Identity mismatch')
            if(!linked.length)continue
            el('logRuns').click()
            if(pick.length!==linked.length||index!==linked[0].first)throw Error('Incorrect player link')
            players++
          }
          el('laneShow').click()
          el('runnerShow').click()
          return {seeks,players}
        }""")
        assert not errors,errors
        print(report)
        app.close()


if __name__=='__main__':
    (browser if '--browser' in sys.argv else check)()

