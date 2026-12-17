"""Account for every internal role interruption on the reconstructed radar."""
from collections import defaultdict
from .replay_motion import distance


def audit(tr,layer,live,blocked,temporal):
    n=len(tr['frames'])
    if len(temporal)!=2*n or len(live)!=n or layer.get('analysis_eligible') is not False:
        raise ValueError('Different gap timeline')
    paths=defaultdict(dict)
    for i,fr in enumerate(tr['frames']):
        patches={p[0]:p for p in layer.get('replacements',{}).get(i,[])}
        for point in fr['team']+layer['fills'].get(i,{}).get('team',[]):
            k=point[0]
            paths[k][i]=patches.get(k,point)[1:3]
    boundaries=set(layer['boundaries'])
    result=[]
    for k,path in paths.items():
        prev=None
        for i,p in path.items():
            if prev is not None and i>prev+1 and all(live[t] and t not in boundaries for t in range(prev+1,i+1)):
                a=path[prev]
                duration=(i-prev)/tr['fps']
                reachable=0
                ambiguous=0
                for t in range(prev+1,i):
                    choices=[]
                    for x,y,shape,opp,ball,ring,label,q,*_ in temporal[2*t+1].tolist():
                        if label!=k or q<165 or shape<max(opp,ball,ring):continue
                        if (distance(a,(x,y))<=1.1+12*(t-prev)/tr['fps'] and
                                distance(p,(x,y))<=1.1+12*(i-t)/tr['fps']):
                            choices.append((x,y))
                    reachable+=bool(choices)
                    ambiguous+=len(choices)>1
                reason=('disputed' if any((t,k) in blocked for t in range(prev,i+1)) else
                        'jump' if distance(a,p)>1.1+12*duration else
                        'multiple' if ambiguous else 'partial' if reachable else 'absent')
                result.append(dict(symbol=k,left=prev,right=i,reason=reason,reachable=reachable,
                                   ambiguous=ambiguous,metres=round(distance(a,p),1)))
            prev=i if live[i] else None
    return sorted(result,key=lambda g:(g['left']-g['right'],g['left'],g['symbol']))

