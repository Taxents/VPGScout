"""Replay retained numeric evidence from the two 1664581 broadcasts."""
import sys,json
from collections import Counter
import numpy as np
from .baseline import LAB
from .check_star_identity import page
from .check_full_opponent import sections,supported
from .selected_motion import trace
from .anonymous_runs import build
from .lineup_report import write_view

VIEW=LAB/'selected-review.html'


def generate():
    data=page(next((LAB/'star-integrated').glob('auto_1664581*/lineup.html')))
    s=data['solo']
    p=s['selected']
    with np.load(LAB/'solo-stream.npz') as v:
        assert str(v['vod'])==str(data['vod']) and v['start']==s['start'] and v['hz']==s['fps']==6
        raw=np.split(v['points'],v['offsets'][1:-1])
    assert s['frames'][len(raw):]==[[[],[]]]
    frames=s['frames'][:len(raw)]
    cuts=set(data['ball_timeline']['camera']['cuts'])
    paths=trace(p,frames,raw,cuts)
    pts={i:pos for w in paths for i,pos in enumerate(w['points'],w['first'])}
    checks={i for w in paths for i in w['checks']}
    assert len(pts)==70 and len(paths)==9 and len(checks)==20
    def perturb(delta):
        return len(trace(dict(p,sightings=[dict(h,i=h['i']+delta,hud=h['hud']+delta)
                         for h in p['sightings']],hud=[t+delta for t in p['hud']]),frames,raw,cuts))
    shifts={d:perturb(d) for d in (-12,-6,6,12)}
    masked=trace(dict(p,sightings=[h for h in p['sightings'] if h['i']!=2001]),frames,raw,cuts)
    assert any(w['first']==1998 and w['last']==2003 and w['points']==[pts[i] for i in range(1998,2004)] for w in masked)
    from .pair_shapes import classify,match
    from math import dist
    from .selected_context import context,follow
    contexts=context(p,frames,raw,cuts)
    anchors={h['i']:h for h in p['sightings']}
    held=[]
    for h in anchors.values():
        for j,point in follow(h,p['colour'],frames,raw,cuts,1):
            if j>h['i'] and j in anchors:
                later=anchors[j]
                held.append([h['i'],j,round(dist(point,later['projected']),3)])
                assert later['key']==h['key'] and dist(point,later['projected'])<=2.5
    extra={i:pos for w in contexts for i,pos in enumerate(w['points'],w['first']) if i not in anchors and i not in pts}
    assert len(extra)==383 and len(held)==20
    print('Forward comparisons',len(held),'distinct endpoints',len({j for _,j,_ in held}))
    votes={}
    controls=Counter()
    lag_scores={}
    near=[]
    for start,x,y,result in sections():
        a=list(map(classify,x))
        b=list(map(classify,y))
        if supported(result) and any(start+j in pts for j in range(len(x))):
            # Hold out the entire candidate interval on both clocks.
            lag_scores[start]={lag:[sum(len(match(a[j][k],b[j+lag][1-k],[0,3]))
                for j in range(3,len(x)-3) if all(start+j+t not in pts for t in range(-3,4)))
                for k in (0,1)] for lag in range(-3,4)}
        for j,groups in enumerate(result['rows']):
            i=start+j
            if i not in pts and i not in extra:continue
            hit=any(point[:2]==pts.get(i,extra.get(i)) for point in groups[0])
            strong=supported(result) and min(len(groups[0])-int(hit),len(groups[1]))>=3
            if i in extra and supported(result) and 9<=j<len(x)-9:
                # The aligned match itself must not select the sample for this control.
                controls['tested']+=1
                for label,offset,side in [('aligned',0,1),('earlier',-9,1),('later',9,1),('other_team',0,0)]:
                    pairs=match(a[j][0],b[j+offset][side],[0,3])
                    controls[label]+=int(any(pair[:2]==extra[i] for pair in pairs))
            if i in pts and strong and not hit:
                distances=[dist(pts[i],(u,v+3)) for u,v,_,q,*_ in y[j].tolist() if q>=160]
                if distances and 2<min(distances)<2.25:near.append(i)
            votes[i]=('yes' if hit else 'unmatched') if strong else 'weak'
    def counts(indices):return Counter(votes.get(i,'outside') for i in indices)
    print('Near misses',near,'Best lag by side',[[max(r,key=lambda l:r[l][k]) for k in (0,1)] for r in lag_scores.values()])
    print('Context',counts(extra),controls)
    (LAB/'selected-context.json').write_text(json.dumps(dict(contexts=contexts,forward=held,additional=counts(extra),controls=controls),indent=2),encoding='utf8')
    p['contexts']=contexts
    report=dict(near=near,lag_scores=lag_scores,vod=data['vod'],start=s['start'],hz=s['fps'],shifted=shifts,all=counts(pts),
                interior=counts(pts.keys()-checks),paths=[dict(w,peer=counts(range(w['first'],w['last']+1))) for w in paths])
    print({k:v for k,v in report.items() if k not in ('paths','lag_scores','near')})
    (LAB/'selected-motion.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    s['layout']='triangles'
    s['runners']=build(s,cuts)
    p['passages']=paths
    write_view(data,VIEW)


def browser():
    from .check_crossing_browser import sync_playwright
    with sync_playwright() as pw:
        app=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        tab=app.new_page()
        errors=[]
        tab.on('pageerror',lambda e: errors.append(str(e)))
        tab.goto(VIEW.as_uri())
        assert not errors,errors
        print(tab.evaluate("""()=>{
          const list=el('selectedPath'),paths=solo.selected.passages
          if(list.length!==paths.length+1)throw Error('Missing paths')
          const arc=ctx.arc,stroke=ctx.stroke,rings=[]
          let pending=null,n=0
          ctx.arc=function(x,y,r,...args){
            if(r===13)pending=[x,y]
            return arc.call(this,x,y,r,...args)
          }
          ctx.stroke=function(...args){
            if(pending)rings.push([...pending,this.strokeStyle])
            pending=null
            return stroke.apply(this,args)
          }
          for(const [j,w] of paths.entries()){
            list.selectedIndex=j+1;list.onchange()
            el('selectedPlay').click();stop()
            if(index!==w.first)throw Error('Bad replay start')
            for(let i=w.first-1;i<=w.last+1;i++){
              rings.length=0;move(i)
              if(i<w.first||i>w.last){
                if(rings.length)throw Error('Leaked past boundary')
                continue
              }
              const [a,b]=w.points[i-w.first],[[x,y,c]]=rings
              if(rings.length!==1||Math.hypot(x-24-(a-14)*792/194,y-16-(b-11)*512/106)>.1||
                 c!==(w.checks.includes(i)?'#ffdc59':'#ffffff'))throw Error('Wrong ring at '+i)
              n++
              rings.length=0;draw(.5)
              if(i===w.last?rings.length:rings.length!==1||rings[0][2]!=='#ffffff')throw Error('Blend at '+i)
            }
          }
          const single=el('starPick')
          single.selectedIndex=1;single.dispatchEvent(new Event('change'))
          if(list.value!==''||soloFocus.sample!==index)throw Error('Cannot return to single sample')
          const play=el('contextPlay'),contexts=solo.selected.contexts
          let total=0
          for(const [j,h] of solo.selected.sightings.entries()){
            single.selectedIndex=j+1;single.dispatchEvent(new Event('change'))
            const w=contexts.find(w=>w.anchor===h.i)
            if(play.disabled!==!w)throw Error('Incorrect availability')
            if(!w)continue
            play.click();stop()
            if(index!==w.first)throw Error('Context start')
            for(let i=w.first-1;i<=w.last+1;i++){
              rings.length=0;move(i)
              if(i<w.first||i>w.last){
                if(rings.length)throw Error('Context overflow')
                continue
              }
              const [a,b]=w.points[i-w.first],[[x,y,c]]=rings
              if(rings.length!==1||Math.hypot(x-24-(a-14)*792/194,y-16-(b-11)*512/106)>.1||
                 c!==(i===h.i?'#ffdc59':'#ffffff'))throw Error('Context ring at '+i)
              total++
            }
          }
          return {paths:paths.length,positions:n,contexts:contexts.length,rendered:total}
        }"""))
        assert not errors,errors
        app.close()


if __name__=='__main__':
    if '--browser' in sys.argv:browser()
    else:generate()
