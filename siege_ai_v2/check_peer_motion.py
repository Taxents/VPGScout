"""Mask primary readings and measure recovered positions on a real dual-view VPG match."""
from collections import Counter,defaultdict
import json,sys
import numpy as np
from .baseline import LAB,save
from .check_full_opponent import source,page
from .check_noir_world import match,positions
from .peer_motion import register,supplement
from .lineup_report import write_view
from .ball_timeline import boundaries_for

REFERENCE=LAB/'continuity-noir-20261213T113644Z'
VIEW=LAB/'opposing-motion.html'


def load():
    folder=next(REFERENCE.glob('auto_1664581*'))
    d=page(folder/'lineup.html')
    f=json.loads((folder/'match_analysis.json').read_text())['frames']
    cuts={i for i,t in enumerate(f) if t['cut']}|boundaries_for(json.loads((folder/'camera-control.json').read_text()))
    live=[t['vis'] for t in f]
    peer={}
    info=source()
    for k,p in enumerate(info['periods']):
        with np.load(LAB/f'opponent-marks-{k}.npz') as raw:
            assert raw['source']==info['views'][1]['vod'] and abs(p['start']+p['delta']-raw['time'])<.001
            rows=np.split(raw['points'],raw['offsets'][1:-1])
            peer.update(register(p,rows,info['windows'][0]['shift'],1480))
    with np.load(LAB/'solo-stream.npz') as raw:
        assert raw['vod']==d['vod'] and raw['start']==d['solo']['start']==1480 and raw['hz']==6
        primary=np.split(raw['points'],raw['offsets'][1:-1])
    assert len(primary)==len(live)-1 and not live[-1]
    primary.append(primary[0][:0])
    return d,peer,live,cuts,primary


def blind(s,peer,live,cuts,primary,n,phase):
    # Hide both detector peaks and the accepted tracks. Exclude derived overlays.
    masked={i for i in range(len(live)) if (i-phase)%24<n}
    trial=dict(frames=[[[],[]] if i in masked else g for i,g in enumerate(s['frames'])])
    raw=[r[:0] if i in masked else r for i,r in enumerate(primary)]
    paths=supplement(trial,peer,live,cuts,raw)
    by=defaultdict(list)
    for t in paths:
        for i,p in enumerate(t['points'],t['first']):
            if i in masked:by[i,t['side']].append(p)
    scores=[Counter(),Counter()]
    for i in masked:
        if not live[i] or i not in peer:continue
        for k in range(2):
            row=positions(t for t in s['frames'][i][k] if t[3]>=145)
            pts=positions(by[i,k])
            stats=scores[int(i>=3000)]
            stats['hidden']+=len(row)
            stats['offered']+=len(pts)
            stats['agreed']+=len(match(pts,row,1.6)[0])
            if len(row)<8:continue
            stats['dense_hidden']+=len(row)
            stats['dense_tested']+=len(pts)
            stats['dense_matches']+=len(match(pts,row,1.6)[0])
            if len(row)==11:
                stats['full_tested']+=len(pts)
                stats['full_matches']+=len(match(pts,row,1.6)[0])
    return scores


def selective(s,peer,live,cuts,primary,n):
    """Hide one measured track per side at a time and score the entire recovered segment."""
    from .replay_motion import distance
    mask={}
    rows=[[list(g) for g in fr] for fr in s['frames']]
    raw=list(primary)
    spans=[]
    for a in range(12,len(live)-n-2,18):
        window=range(a-2,a+n+2)
        if any(i in cuts or not live[i] or i not in peer for i in window):continue
        for side in range(2):
            candidates=[{p[2]:p for p in rows[i][side] if p[3]>=190} for i in window]
            keys=sorted(set.intersection(*(set(d) for d in candidates)))
            if not keys:continue
            key=keys[(a//18+side)%len(keys)]
            spans.append((a,side))
            for i in range(a,a+n):
                p=candidates[i-a+2][key]
                mask[i,side]=p
                rows[i][side].remove(p)
                keep=np.linalg.norm(raw[i][:,:2].astype(float)-p[:2],axis=1)>4
                raw[i]=raw[i][keep]
    paths=supplement(dict(frames=rows),peer,live,cuts,raw)
    stats=Counter(windows=len(spans),hidden=len(mask))
    for a,k in spans:
        found=set()
        for w in paths:
            start=w['first']
            stop=start+len(w['points'])
            if w['side']!=k or stop<=a or start>=a+n:continue
            overlap=range(max(a,start),min(stop,a+n))
            errors=[distance(w['points'][i-start],mask[i,k]) for i in overlap]
            if min(errors)>2.5:continue
            stats['near']+=len(errors)
            found.update(i for i,e in zip(overlap,errors) if e<=1.6)
            if len(errors)==n and max(errors)<=1.6:
                stats['whole']+=1
                break
        stats['recovered']+=len(found)
    return stats


def continuity(s,live,cuts):
    count=np.asarray([[len(g) for g in fr] for fr in s['frames']])
    for w in s.get('contrast',[]):count[w['end']+1:w['start'],w['side']]+=1
    def audit():
        idx=[i for i in range(1,len(count)-1) if i not in cuts and i+1 not in cuts and all(live[i-1:i+2])]
        dips=np.maximum(0,np.minimum(count[:-2],count[2:])-count[1:-1])[np.array(idx)-1]
        assert count.max()<=11
        return dict(dips=dips.sum(0).tolist(),complete=int(sum(count.min(1)==11)),eight_each=int(sum(count.min(1)>=8)))
    before=audit()
    for w in s['peer_paths']['paths']:count[w['first']:w['first']+len(w['points']),w['side']]+=1
    after=audit()
    assert all(x<=y for x,y in zip(after['dips'],before['dips']))
    return dict(before=before,after=after)


def generate():
    data,peer,live,cuts,raw=load()
    s=data['solo']
    controls={}
    for dt in (0,-9,9,-15,15,'other'):
        shifted={i:g[::-1] for i,g in peer.items()} if dt=='other' else {i+dt:g for i,g in peer.items()}
        paths=supplement(s,shifted,live,cuts,raw)
        controls[str(dt)]=dict(paths=len(paths),samples=sum(len(t['points']) for t in paths))
        if dt==0:
            s['peer_paths']=dict(paths=paths,analysis_eligible=False)
            write_view(data,VIEW)
    print(controls,flush=True)
    scores={}
    for n in (3,6,9):
        for phase in (10,18):
            stat=blind(s,peer,live,cuts,raw,n,phase)
            print(n,phase,stat,flush=True)
            scores[f'{n}_{phase}']=stat
    single={n:selective(s,peer,live,cuts,raw,n) for n in (3,6,9)}
    dips=continuity(s,live,cuts)
    print(single,dips)
    save(LAB/'peer-motion-results.json',dict(controls=controls,masked=scores,single=single,continuity=dips))
    assert controls['0']['samples']>5*max(v['samples'] for k,v in controls.items() if k!='0')


if __name__=='__main__' and '--browser' not in sys.argv:generate()


def browser(view):
    from .check_crossing_browser import sync_playwright
    with sync_playwright() as pw:
        app=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        tab=app.new_page()
        errors=[]
        tab.on('pageerror',lambda e: errors.append(str(e)))
        tab.goto(view.as_uri())
        assert not errors,errors
        print(tab.evaluate("""()=>{
          const toggle=el('peerEstimate'),jump=el('nextPeer')
          if(toggle.checked)throw Error('Default on')
          const raw=JSON.stringify(solo.frames)
          const paths=solo.peer_paths.paths
          let total=0
          const arc=ctx.arc,stroke=ctx.stroke,rings=[]
          let at=null
          ctx.arc=function(x,y,r,...args){
            at=r===13?[x,y]:null
            return arc.call(this,x,y,r,...args)
          }
          ctx.stroke=function(...args){
            if(at&&ctx.strokeStyle==='#baf995')rings.push(at)
            at=null
            return stroke.apply(this,args)
          }
          for(const w of paths){
            move(w.first-1)
            jump.click()
            if(index!==w.first||!toggle.checked)throw Error('Navigation')
            for(const [j,[x,y]] of w.points.entries()){
              rings.length=0
              move(w.first+j)
              const group=peerRecovery.frames[index][w.side]
              if(group.length>11||new Set(group.map(p=>p[2])).size!==group.length)throw Error('duplicate')
              if(!rings.some(([a,b])=>Math.hypot(a-24-(x-14)*792/194,b-16-(y-11)*512/106)<.1))
                throw Error('Missing secondary marker '+index)
              if(!el('detail').textContent.includes('Opposing radar'))throw Error('Missing explanation')
              total++
            }
          }
          if(cameraRecovery){
            el('nextEstimate').click()
            if(toggle.checked)throw Error('Camera conflict')
            jump.click()
            if(el('cameraEstimate').checked)throw Error('Peer conflict')
          }
          toggle.click()
          if(el('detail').textContent.includes('Opposing radar')||raw!==JSON.stringify(solo.frames))throw Error('Leak')
          return {paths:paths.length,positions:total}
        }"""))
        assert not errors,errors
        app.close()


if __name__=='__main__' and '--browser' in sys.argv:
    if '--worker' in sys.argv:
        folder=LAB/sys.argv[sys.argv.index('--worker')+1]
        view=next(folder.glob('auto_1664581*/lineup.html'))
        run=json.loads(view.with_name('match_analysis.json').read_text())
        assert not run['coverage']['verified'] and not run['player_telemetry']
        assert all(e['category']=='GOAL' for e in run['events'])
        print(run['coverage']['opposing_view']['peer_samples'],run['coverage']['lineup_tracking']['peer_paths'])
        browser(view)
    else:browser(VIEW)

