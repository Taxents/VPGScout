"""Paired review on the alternate Clubs layout. Anonymous, outside the match database."""
import json,sys,math
from collections import Counter
from pathlib import Path
import numpy as np
from .baseline import APP,LAB,digest,save
from .check_disc import score,DISCS
from .hud_recovery import reconstruct

# Independently read from the 4x source crop. Compare in standard radar pixels.
BANNER=[(9+(x/4-19)*203/183,64+(y/4+45-106)*203/183) for x,y in
        [(419,145),(538,164),(496,185),(397,183),(387,197),(352,220),
         (430,244),(512,265),(391,278),(502,310),(723,244)]]
# Readable triangles at 14:10. Partial labels, including two overlapping shirts.
BOX=[(97,47),(211,64),(112,56),(76,83),(83,60),(40,80),(45,56),(60,71),(56,73)]


def display(team,rows,accepted,cuts,channel):
    """Preserve local observations during identity ambiguity and label short joins."""
    frames=[[[x,y,k,'track'] for x,y,k in frame] for frame in team]
    prev={}
    for i,frame in enumerate(team):
        if i in cuts or not accepted[i]:prev.clear()
        if not accepted[i]:continue
        for x,y,k in frame:
            if k in prev:
                j,u,v=prev[k]
                if 1<i-j<=3 and math.hypot(x-u,y-v)<=3.5*(i-j):
                    path=[]
                    for t in range(j+1,i):
                        a=(t-j)/(i-j)
                        p=[round(u+a*(x-u),2),round(v+a*(y-v),2)]
                        if len(frames[t])>=11 or any(math.dist(q[:2],p)<3 for q in frames[t]):break
                        r=rows[t]
                        if any(math.dist(q[:2],p)<3 for q in r[r[:,channel]>=215].tolist()):break
                        path.append((t,p))
                    else:
                        for t,p in path:frames[t].append([*p,k,'join'])
            prev[k]=(i,x,y)
        if i==0 or i+1==len(team) or i in cuts or i+1 in cuts:continue
        if not accepted[i-1] or not accepted[i+1]:continue
        def strong(t):
            r=rows[t]
            return r[r[:,channel]>=215,:2].astype(float)
        points=strong(i)
        if len(points)>11:continue
        before,after=strong(i-1),strong(i+1)
        additions=[]
        for p in points:
            if any(math.dist(p,q[:2])<2 for q in frames[i]):continue
            if all(np.any(np.linalg.norm(side-p,axis=1)<=4) for side in (before,after)):
                additions.append([int(p[0]),int(p[1]),None,'unlinked'])
        if len(frames[i])+len(additions)<=11:frames[i].extend(additions)
    return frames


def build(stem,d):
    with np.load(LAB/(stem+'-stream.npz'),allow_pickle=False) as z:
        weights='radar-fade.pt' if stem=='registered-fade' else 'radar-motion-triangles.pt'
        if (str(z['model'])!=digest(LAB/weights) or str(z['vod'])!='2955082351' or
            int(z['start'])!=42 or int(z['hz'])!=6 or d['match_id']!=1656073 or
            d['fps']!=6 or d['offset']!=42):raise ValueError('Wrong fixture or detector')
        p=z['points']
        off=z['offsets']
        s=z['states']
    rows=[p[a:b] for a,b in zip(off,off[1:])]
    f,b,t,o=reconstruct(rows,s,d['live'],d['cuts'])
    ok=[bool(l and m) for l,m in zip(d['live'],f,strict=True)]
    left=display(t,rows,ok,b,2)
    right=display(o,rows,ok,b,3)
    camera=None
    if stem=='registered-fade':
        from .anonymous_projection import supplement
        cache=json.loads((LAB/'anonymous-projections.json').read_text())
        if (cache['source']!=digest(LAB/(stem+'-stream.npz')) or
            cache['camera']!=digest(LAB/'anonymous-feet.json')):
            raise ValueError('Stale camera projections')
        camera=supplement(left,cache['samples'])
        assert all(len(frame)<=11 and (ok[i] or not frame) for i,frame in enumerate(camera))
    def coverage(a,c):
        return dict(eight=sum(min(len(x),len(y))>=8 for x,y in zip(a,c)),
                    full=sum(len(x)==len(y)==11 for x,y in zip(a,c)))
    def checks(a,c):
        discs=Counter()
        for sec,targets in {**DISCS,210:BANNER}.items():discs.update(score(targets,c[(sec-42)*6]))
        return dict(discs=discs,box_visible_hits=score(BOX,a[4848])['correct'],
                    blank_errors=sum(len(a[i])+len(c[i]) for i in range(2160,2178)))
    stats=dict(live=sum(d['live']),recovered=int(sum(s!=f)),changes=len(b-set(d['cuts'])),
               tracked=coverage(t,o),display=coverage(left,right),
               check_tracks=checks(t,o),check_display=checks(left,right),
               provenance=Counter(q[3] for team in (left,right) for frame in team for q in frame))
    assert all(len(frame)<=11 and (ok[i] or not frame) for team in (left,right) for i,frame in enumerate(team))
    if camera is not None:
        stats['with_camera']=coverage(camera,right)
        stats['camera_added']=sum(map(len,camera))-sum(map(len,left))
        stats['camera_frames']=sum(len(x)>len(y) for x,y in zip(camera,left))
        left=camera
    print(stem,stats,flush=True)
    return dict(frames=list(zip(left,right)),mode=f,live=d['live'],cuts=sorted(b)),stats


def run():
    d=json.loads((LAB/'anonymous-1656073'/'camera-control.json').read_text())
    _,base=build('registered-disc',d)
    data,new=build('registered-fade',d)
    output=LAB/'alternate-radar.html'
    html=Path(__file__).with_name('hud_review.html').read_text(encoding='utf-8-sig')
    output.write_text(html.replace('__REVIEW__',json.dumps(data,separators=(',',':'))),encoding='utf8')
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(output.as_uri())
        motion=page.evaluate("""()=>{
          let checked=0,camera=0
          for(let i=0;i<data.frames.length-1;i++)for(let side=0;side<2;side++){
            const mid=motion(i,side,.5)
            const a=visible(i,side).length,b=cuts.has(i+1)?a:visible(i+1,side).length
            if(mid.reduce((sum,p)=>sum+p[4],0)!==(a+b)/2)throw Error('Missing or duplicated marker')
            if(mid.some(p=>!Number.isFinite(p[0]+p[1])))throw Error('Invalid motion')
            camera+=mid.filter(p=>p[3]==='camera'&&p[4]===1).length
            checked++
          }
          return {checked,camera}
        }""")
        assert motion['camera']>0
        new['motion']=motion
        page.click('#faint')
        assert page.evaluate("visible(2748,0).some(q=>q[3]==='camera')")
        page.uncheck('#camera')
        assert not page.evaluate("visible(2748,0).some(q=>q[3]==='camera')")
        page.click('#box')
        assert page.evaluate('visible(4848,0).length')==9
        page.uncheck('#extra')
        assert page.evaluate('visible(4848,0).length')==7
        page.click('#blank')
        assert page.evaluate('visible(2160,0).length+visible(2160,1).length')==0
        page.click('#banner')
        assert page.evaluate('visible(1008,1).length')==11
        page.click('#play')
        page.wait_for_function('pos>1010',timeout=4000)
        page.click('#play')
        assert not errors,errors
        browser.close()
    save(LAB/'alternate-radar.json',dict(original=base,fade=new,browser='passed',scope='anonymous radar and camera display only'))


if __name__=='__main__':run()
