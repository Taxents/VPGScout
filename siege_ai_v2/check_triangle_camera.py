"""Audit camera-inferred positions against the second broadcast and exercise the opt-in UI."""
import json,sys
from collections import Counter,defaultdict

from .baseline import LAB,save
from .check_noir_world import peer_frames,positions,match
from .check_star_identity import page


def comparison(paths,peer=None):
    if peer is None:peer=peer_frames()
    result=Counter()
    pool=defaultdict(list)
    for w in paths:
        for i,pt in enumerate(w['points'],w['first']):pool[i].append(pt)
    for i,g in pool.items():
        result['estimated']+=len(g)
        if i not in peer:continue
        result['comparable']+=len(g)
        hits=len(match(positions(g),peer[i][0],1.6)[0])
        result['matched']+=hits
        if len(peer[i][0])==11:
            result['complete']+=len(g)
            result['complete_matches']+=hits
        if not all(i+j in peer for j in (-9,9)):continue
        result['controlled']+=len(g)
        for label,j,k in [('aligned',0,0),('early',-9,0),('late',9,0),('other',0,1)]:
            result[label]+=len(match(positions(g),peer[i+j][k],1.6)[0])
    return result


def browser(view):
    from .check_crossing_browser import sync_playwright
    with sync_playwright() as pw:
        app=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        tab=app.new_page()
        errors=[]
        tab.on('pageerror',lambda e: errors.append(str(e)))
        tab.goto(view.as_uri())
        print(tab.evaluate("""()=>{
          const toggle=el('cameraEstimate'),jump=el('nextEstimate')
          if(toggle.checked)throw Error('Default on')
          const raw=JSON.stringify(solo.frames)
          const paths=solo.camera_paths.paths
          let total=0
          const arc=ctx.arc, rings=[]
          ctx.arc=function(x,y,r,...args){
            if(r===10)rings.push([x,y])
            return arc.call(this,x,y,r,...args)
          }
          for(const w of paths){
            move(w.first-1)
            jump.click()
            if(index!==w.first||!toggle.checked)throw Error('Navigation')
            for(const [j,[x,y]] of w.points.entries()){
              rings.length=0
              move(w.first+j)
              const group=cameraRecovery.frames[index][0]
              if(group.length>11||new Set(group.map(p=>p[2])).size!==group.length)throw Error('duplicate')
              if(!rings.some(([a,b])=>Math.hypot(a-24-(x-14)*792/194,b-16-(y-11)*512/106)<.1))
                throw Error('Missing dashed ring '+index)
              if(!el('detail').textContent.includes('Camera estimates active'))throw Error('Missing explanation')
              total++
            }
          }
          toggle.click()
          if(el('detail').textContent.includes('Camera estimates active')||raw!==JSON.stringify(solo.frames))throw Error('Leak')
          return {paths:paths.length,positions:total}
        }"""))
        assert not errors,errors
        app.close()


def check(folder):
    run=next(folder.glob('auto_1664581*'))
    view=run/'lineup.html'
    v=json.loads((run/'match_analysis.json').read_text())
    coverage=v['coverage']
    assert coverage['anonymous_pitch']['analysis_eligible'] is False
    assert not coverage['verified'] and not coverage['named_tracks'] and not coverage['control_count']
    assert not v['player_telemetry'] and not v['motifs'] and not v['offball_runs']
    assert all(r['category']=='GOAL' for r in v['events'])
    data=page(view)
    s=data['solo']
    for i,f in enumerate(v['frames']):
        assert f['rest'] is None and f['stag'] is None
        for j,k in enumerate('ha'):
            assert len(f[k])<=11
            observed=positions(p for p in s['frames'][i][j] if p[3]>=145)
            for tid,x,y,gk,name,role in f[k]:
                assert not name and not role and not gk
                assert ((abs(observed-[x,y])<.006).all(axis=1)).any()
    camera=s['camera_paths']
    assert camera['analysis_eligible'] is False
    stats=comparison(camera['paths'])
    print(camera['checks'],stats)
    from .check_noir_holdout import peer_period
    peers={i:g for k in (0,1) for i,g in peer_period(k).items() if 5<=len(g[0])<=11}
    broad=comparison(camera['paths'],peers)
    print('All timed sections',broad)
    save(folder/'camera-positions.json',dict(visible=camera['checks'],missing=stats,broad=broad))
    if '--browser' in sys.argv:browser(view)


if __name__=='__main__':check(LAB/sys.argv[1])
