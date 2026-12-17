"""An anonymous replay for the local ACG and DP halves."""
from pathlib import Path
import json,sys
from .baseline import APP,LAB
from .hud_review import display
from .anonymous_geometry import geometry
from .anonymous_projection import supplement


def render(rows,masks,samples,live,cuts,stop):
    # Association consumes thresholded observations. The underlying score remains intact.
    association=[]
    for row,mask in zip(rows,masks,strict=True):
        clone=row.copy()
        clone[mask,3]=clone[mask,3].clip(min=215)
        association.append(clone)
    tri,disc=geometry(association,live,cuts)
    left=display(tri,association,live,cuts,2)
    right=display(disc,association,live,cuts,3)
    combined=supplement(left,samples)
    added=[len(a)-len(b) for a,b in zip(combined,left)]
    # Pick a sustained example over two seconds to avoid a single-frame showcase.
    start=max(range(len(added)-12),key=lambda i:sum(added[i:i+12]))
    marks=[[370*6,'06:10 · First half'],[stop,'08:00 · Half change'],
           [stop+210*6,'11:30 · Crowded box'],[stop+217*6,'11:37 · Overlap'],
           [start,'Camera recovery']]
    data=dict(local=True,title='ACG PCS · DP ESPORT',offset=0,initial=370*6,bookmarks=marks,
              frames=list(zip(combined,right)),cuts=sorted(cuts),live=live,mode=[3]*len(rows))
    html=Path(__file__).with_name('hud_review.html').read_text(encoding='utf-8-sig')
    payload=json.dumps(data,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    output=LAB/'perspective-review.html'
    output.write_text(html.replace('__REVIEW__',payload),encoding='utf8')
    sys.path.insert(0,str(APP/'target/ui-test-deps'))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--disable-gpu','--mute-audio'])
        page=browser.new_page()
        errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.goto(output.as_uri())
        assert not page.is_visible('#source')
        for index,label in marks:
            page.get_by_text(label,exact=True).click()
            assert page.evaluate('pos')==index
        page.click('#play')
        page.wait_for_function('t=>pos>=t+3',arg=start,timeout=4000)
        page.click('#play')
        page.uncheck('#camera')
        assert page.evaluate("!visible(Math.floor(pos),0).some(p=>p[3]==='camera')")
        assert page.evaluate("""()=>data.frames.every((f,i)=>f.every(r=>r.length<=11&&(data.live[i]||!r.length)))""")
        assert not errors,errors
        browser.close()
    def coverage(side):
        return dict(eight=sum(min(len(a),len(b))>=8 for a,b in zip(side,right)),
                    full=sum(len(a)==len(b)==11 for a,b in zip(side,right)))
    stats=dict(before=coverage(left),after=coverage(combined),added=sum(added),start=start,browser='passed')
    print(stats)
    return stats
