"""Compare projected feet against opposite-side HUD markers on a different broadcaster."""
import json
import cv2,numpy as np
from .baseline import LAB,digest,save
from .fast_players import MODEL
from .perspective_radar import normalize,disc_support,INVERSE
from .anonymous_projection import infer,learn,match
from .check_anonymous_projection import agreement,dropout

# Visible centres at three times on the original 300 x 160 crop enlarged three times.
# Overlapping discs unresolved at the second-half corner count as one visible centre.
CENTRES={(0,370):[(429,155),(537,142),(537,170),(732,220),(514,226),(543,233),
                  (454,245),(388,216),(385,305),(558,288),(495,321)],
         (1,210):[(169,227),(549,135),(562,154),(657,168),(685,158),(726,177),
                  (732,198),(719,211),(585,256),(534,282)],
         (1,217):[(165,209),(328,131),(338,165),(363,166),(416,155),(322,201),
                  (400,254),(482,222),(516,257)]}


def run():
    d=json.loads((LAB/'gpu-auto-kit'/'camera-control.json').read_text())
    body=json.loads((LAB/'perspective-feet.json').read_text())
    feet=body['rows']
    with np.load(LAB/'perspective-radar.npz') as z:
        if (d['match_id']!=1653934 or d['fps']!=6 or str(z['model'])!=digest(LAB/'radar-fade.pt')
            or body['weights']!=digest(MODEL)):raise ValueError('Different source or model')
        p=z['points']
        off=z['offsets']
    raw=[p[a:b] for a,b in zip(off,off[1:])]
    ok=np.array(d['live']).astype(bool)
    cuts=set(d['cuts'])|set(body['periods'])
    stop=body['periods'][1]
    result={}
    for name in ('flat','corrected','motion'):
        rows=[normalize(r,name=='flat') for r in raw]
        m=disc_support(rows,ok,cuts,stop) if name=='motion' else [r[:,3]>=215 for r in rows]
        model=learn(feet,rows,ok,stop,m)
        samples,fits=infer(feet,rows,ok,cuts,model,m)
        checks={}
        for (half,sec),targets in CENTRES.items():
            i=body['periods'][half]+6*sec
            visible=np.array(targets)/3-[22,0]
            target=visible-[16,16] if name=='flat' else cv2.perspectiveTransform(visible[None],INVERSE)[0]
            discs=rows[i][m[i],:2]
            _,_,err=match(discs,target,3)
            checks[f'{half+1}h-{sec}']=dict(visible=len(targets),matched=len(err),proposed=len(discs))
        report=dict(model=model,positions=sum(map(len,samples)),frames=sum(map(bool,samples)),
                    checks=checks,clear=agreement(samples,rows,ok,stop,8),
                    dropout=dropout(samples,rows,ok,cuts,stop))
        result[name]=report
        print(name,report,flush=True)
    from .perspective_review import render
    result['viewer']=render(rows,m,samples,d['live'],cuts,stop)
    save(LAB/'perspective-transfer.json',dict(live=int(sum(ok)),elapsed=body['seconds'],results=result))


if __name__=='__main__':run()
