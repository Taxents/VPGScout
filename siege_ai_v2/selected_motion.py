"""Short selected-player candidate passages between direct camera sightings."""
from math import dist
from .radar_world import meters


def trace(selected,frames,raw,cuts):
    if selected.get('analysis_eligible') is not False or len(raw)!=len(frames):
        raise ValueError('Different selected-player timeline')
    hits=selected['sightings']
    colour=selected['colour']
    hud=set(selected['hud'])
    if any(not 0<=h['i']<len(frames) for h in hits) or any(
            x['i']>=y['i'] for x,y in zip(hits,hits[1:])):
        raise ValueError('Unordered camera sightings')
    out=[]
    for left,right in zip(hits,hits[1:]):
        a,b=left['i'],right['i']
        key=left['key']
        if not 1<=b-a<=18 or right['key']!=key:continue
        if any(h['anchors']<4 or h['hud'] not in hud or abs(h['i']-h['hud'])>36 for h in (left,right)):continue
        chain=[]
        evidence=[]
        for i in range(a,b+1):
            if i in cuts:break
            team=frames[i][0]
            candidates=[p for p in team if p[2]==key]
            if len(candidates)!=1 or not 7<=sum(p[3]>=180 for p in team)<=11:break
            x,y,_,q=candidates[0]
            if q<190 or not 14<=x<=208 or not 11<=y<=117:break
            point=[x,y]
            if any(k!=key and dist(point,(u,v))<4 for u,v,k,_ in team):break
            if chain:
                step=dist(chain[-1],point)
                if step>4.2 or any(k!=key and dist(chain[-1],(u,v))<step+1.1 for u,v,k,_ in team):break
                if any(k!=key and dist(point,(u,v))<step+1.1 for u,v,k,_ in frames[i-1][0]):break
            marks=[p for p in raw[i].tolist() if p[2]>=145 and p[6]==colour and p[7]>=180]
            matches=[p for p in marks if p[:2]==point and p[2]==q]
            if len(matches)!=1:break
            # A second colour candidate is relevant only if reachable from both anchors.
            if any(p[:2]!=point and dist(p[:2],left['projected'])<=2.5+4.2*(i-a)
                   and dist(p[:2],right['projected'])<=2.5+4.2*(b-i) for p in marks):break
            hit=left if i==a else right if i==b else None
            if hit and (dist(point,hit['projected'])>2.5 or
                        abs(hit['error']-dist(point,hit['projected']))>.011):break
            chain.append(point)
            evidence.append(matches[0][7])
        else:
            if out and out[-1]['last']==a and out[-1]['key']==key:
                w=out[-1]
                w['last']=b
                w['checks'].append(b)
                w['points'].extend(chain[1:])
                w['min_colour']=min(w['min_colour'],min(evidence))
            else:
                out.append(dict(first=a,last=b,key=key,points=chain,checks=[a,b],
                                min_colour=min(evidence),action_eligible=False))
    result=[]
    for w in out:
        if w['last']-w['first']<4:continue
        p=w['points']
        w['displacement_m']=round(dist(meters(*p[0]),meters(*p[-1])),1)
        result.append(w)
    return result

