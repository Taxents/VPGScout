"""Cross-layout CPU regression. Scores visible movement only."""
import sys
import json
from time import perf_counter
from .baseline import LAB,save
from .check_star_identity import page
from .lineup_report import write_view,write_report,radar_only_inputs
from .anonymous_runs import build

SOURCES={'noir':'seven-review/lineup.html','mindset':'seven-mindset.html','villarreal':'contrast-villarreal.html'}


def generate():
    summary={}
    for name,file in SOURCES.items():
        data=page(LAB/file)
        s=data['solo']
        s.setdefault('layout','triangles')
        cuts=s.get('cuts',data.get('ball_timeline',{}).get('camera',{}).get('cuts',[]))
        start=perf_counter()
        z=build(s,cuts)
        runtime=perf_counter()-start
        rows=z['clips']
        assert all(w['direction']==(1 if (w['side']==0) == ((w['first']<len(s['frames'])/2) != (name=='villarreal')) else -1) for w in rows)
        assert not any(key.endswith('_uid') or key in ('team','control_samples') for w in rows for key in w)
        first,kind={'mindset':(1464,'Runner opened gap'),'villarreal':(3808,'Opponent opened gap'),
                    'noir':(3166,'Runner approached second player')}[name]
        example=next(w for w in rows if w['first']==first and w['kind']==kind)
        s['runners']=z
        summary[name]=dict(vod=data['vod'],start=s['start'],layout=s['layout'],clips=len(rows),seconds=round(runtime,3),
                           counts=z['counts'],eligible=z['eligible_windows'],example=example)
        write_view(data,LAB/('runs-'+name+'.html'))
        print(name,len(rows),z['counts'])
    save(LAB/'anonymous-runs.json',summary)


def automatic():
    import numpy as np
    from .check_disc_centres import source
    _,live,cuts,start=source()
    info=json.loads((LAB/'disc-holdout.json').read_bytes())
    raw=np.load(LAB/('layout-stream-'+info['vod']+'.npz'))
    selected=np.split(raw['points'],raw['offsets'][1:-1])
    symbols=radar_only_inputs(dict(anonymous_shapes=selected,shape_layout='discs'),
                              info['lobby'],info['coverage'],'0-2',6)
    dest=LAB/'runs-automatic'
    dest.mkdir(exist_ok=True)
    summary=write_report(dest,info['mid'],info['teams'],[],None,symbols,6,start,
                         'https://www.twitch.tv/videos/'+info['vod'],live,cuts=cuts)
    data=page(dest/'lineup.html')
    assert summary['anonymous_radar']['run_clips']>0
    assert data['solo']['runners']==page(LAB/'runs-villarreal.html')['solo']['runners']
    assert not data['tracking'] and not data['players'] and not data.get('control')
    print('Automatic report matches',summary['anonymous_radar']['run_clips'])


def browser():
    from .check_crossing_browser import sync_playwright
    with sync_playwright() as pw:
        app=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        for name in SOURCES:
            tab=app.new_page()
            errors=[]
            tab.on('pageerror',lambda e: errors.append(str(e)))
            tab.goto((LAB/('runs-'+name+'.html')).as_uri())
            report=tab.evaluate("""()=>{
              const list=el('runnerPick'),kind=el('runnerKind'),clips=solo.runners.clips
              if(el('runnerPanel').hidden||list.length!==clips.length)throw Error('Missing candidates')
              const arc=ctx.arc, rings=[]
              ctx.arc=function(x,y,r,...args){
                if(r===17)rings.push([x,y])
                return arc.call(this,x,y,r,...args)
              }
              let samples=0
              for(const [j,w] of clips.entries()){
                list.selectedIndex=j;list.onchange()
                if(index!==w.first||!el('soloMode').checked||
                   !el('runnerEvidence').textContent.includes('Anonymous shapes only'))throw Error('Incorrect selection')
                for(let i=w.first;i<=w.last;i++){
                  rings.length=0;move(i)
                  const p=solo.frames[i][w.side].find(p=>p[2]===w.runner&&p[3]>=180)
                  if(!p||!rings.some(([x,y])=>Math.hypot(x-24-(p[0]-14)*792/194,y-16-(p[1]-11)*512/106)<.1))
                    throw Error('Ring displaced at '+i)
                  samples++
                }
              }
              for(const [j,opt] of [...kind.options].entries()){
                kind.selectedIndex=j;kind.onchange()
                if(!list.length)throw Error('Empty filter')
                el('runnerPlay').click();stop()
              }
              rings.length=0;el('runnerClear').click()
              if(rings.length)throw Error('Overlay remained visible')
              return {clips:clips.length,samples}
            }""")
            assert not errors,errors
            print(name,report)
            tab.close()
        app.close()


if __name__=='__main__':
    if '--browser' in sys.argv:browser()
    else:
        generate()
        automatic()

