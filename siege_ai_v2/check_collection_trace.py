"""Regression on the public ATL–SG archive and generated browser review."""
from copy import deepcopy
import sys
from .check_flight_radar import LAB, load
from .baseline import save
from .exchange_review import attach_pressure
from .radar_world import reconstruct
from .lineup_report import write_view


def check(tag):
    data, detail = load(tag)
    review = data['exchange_review']
    old = deepcopy(review)
    control = deepcopy(data['control'])
    world = reconstruct(data, detail)
    attach_pressure(review, world, data['control'], data['players'], detail)
    assert control == data['control']
    if tag == 'collection':
        assert old == review
    stripped = deepcopy(review)
    for value in (stripped, old):
        for row in value['episodes']:
            row.pop('trace', None)
    assert stripped == old
    traces = {r['first']:r['trace'] for r in review['episodes'] if 'trace' in r}
    assert all(not x['action_eligible'] for x in traces.values())
    lead = traces[3889]['movement']
    assert (lead['first'],lead['last'],lead['samples']) == (3890,3898,9)
    assert traces[5320]['collector'] and not traces[5320]['movement']
    row = next(r for r in review['episodes'] if r['first']==3889 and 'trace' in r)
    assert not row['decisive_winner'] and not row['loss_responsibility']
    relations = [review['approaches'][i]['collection'] for i in row['approaches']]
    assert any(p and p['kind']=='Separate tracks at collection' and p['distance_m']>9 for p in relations)
    assert any(p and p['kind']=='Possible radar to camera continuation' for p in relations)
    result = dict(episodes=len(review['episodes']), traced=len(traces),
                  both=sum(bool(t['prior'] and t['collector']) for t in traces.values()),
                  collecting=sum(bool(t['collector']) for t in traces.values()),
                  movement=sum(bool(t['movement']) for t in traces.values()), example=traces[3889], relations=relations)
    print(result)
    save(LAB/(tag+'-trace.json'),result)
    write_view(data,LAB/(tag+'-trace-review.html'))


def browser(tag):
    from .check_crossing_browser import sync_playwright
    with sync_playwright() as pw:
        app=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=app.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto((LAB/(tag+'-trace-review.html')).as_uri())
        report=page.evaluate("""()=>{
          const type=el('exchangeType'), pick=el('exchangePick'), times=el('exchangeTimes')
          type.value='trace';type.onchange()
          const traces=data.exchange_review.episodes.filter(r=>r.trace)
          if(pick.length!==traces.length)throw Error('Missing rows')
          let seeks=0,plays=0
          for(const [j,row] of traces.entries()){
            pick.selectedIndex=j;pick.onchange()
            const t=row.trace
            const buttons=[...times.querySelectorAll('button')]
            const find=key=>buttons.find(b=>b.textContent.startsWith(key))
            for(const [key,p] of [['Prior control',t.prior],['Collection',t.collector],['Movement starts',t.movement]]){
              if(Boolean(p)!==Boolean(find(key)))throw Error('Unexpected button '+key)
              if(!p)continue
              find(key).click()
              if(index!==(p.first??p.samples[0]))throw Error('Wrong sample')
              seeks++
            }
            if(t.movement){
              find('Play through collection').click()
              if(index!==t.movement.first)throw Error('Wrong replay')
              stop();plays++
            }
            if(!el('exchangeLinks').textContent.includes('responsibility unconfirmed'))throw Error('Missing warning')
          }
          pick.selectedIndex=traces.findIndex(r=>r.first===3889);pick.onchange()
          const link=prefix=>[...times.querySelectorAll('button')].find(b=>b.textContent.startsWith(prefix))
          link('Open camera proposal').click()
          if(type.value!=='camera'||index!==3889)throw Error('Missing proposal')
          link('Open tracked contacts').click()
          if(type.value!=='same'||index!==3889||!link('Movement starts'))throw Error('Missing return')
          return {rows:traces.length,seeks,plays,links:2}
        }""")
        assert not errors,errors
        print(report)
        app.close()


if __name__=='__main__':
    (browser if '--browser' in sys.argv else check)(sys.argv[1])

