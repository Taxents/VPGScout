"""Short runs of unambiguous detections around a single camera observation."""
from math import dist


def follow(hit,colour,frames,raw,cuts,direction):
    """Stop at the first uncertain sample. No other sightings used."""
    if direction not in (-1,1):raise ValueError('Invalid direction')
    anchor=hit['i']
    if hit['anchors']<4 or abs(anchor-hit['hud'])>36:return
    previous=None
    for t in range(19):
        i=anchor+direction*t
        if not 0<=i<len(frames) or i in cuts:break
        team=frames[i][0]
        if not 7<=sum(p[3]>=180 for p in team)<=11:break
        rows=raw[i].tolist()
        visible=[r for r in rows if r[2]>=145]
        origin=hit['projected'] if not t else previous
        radius=2.5 if not t else 4.2
        options=[r for r in visible if r[6]==colour and r[7]>=180 and dist(origin,r[:2])<=radius]
        if len(options)!=1:break
        mark=options[0]
        pt=mark[:2]
        if mark[2]<190 or not 14<=pt[0]<=208 or not 11<=pt[1]<=117:break
        matches=[p for p in team if p[:2]==pt and p[3]==mark[2]]
        if len(matches)!=1 or matches[0][2]!=hit['key']:break
        if sum(p[2]==hit['key'] for p in team)!=1:break
        if any(p[2]!=hit['key'] and dist(pt,p[:2])<4 for p in team):break
        if sum(dist(pt,r[:2])<4 for r in visible)!=1:break
        step=dist(origin,pt)
        if not t:
            if abs(step-hit['error'])>.011:break
        else:
            if sum(dist(origin,r[:2])<step+1.1 for r in visible)!=1:break
            if sum(dist(pt,r[:2])<step+1.1 for r in prior)!=1:break
        yield i,pt
        previous=pt
        prior=visible


def context(selected,frames,raw,cuts):
    if selected.get('analysis_eligible') is not False or len(raw)!=len(frames):
        raise ValueError('Different context timeline')
    hits=selected['sightings']
    hud=set(selected['hud'])
    if len({h['i'] for h in hits})!=len(hits):raise ValueError('Duplicate camera sighting')
    anchors={h['i']:h['key'] for h in hits}
    proposals={}
    claims={}
    for h in hits:
        i=h['i']
        if h['hud'] not in hud:continue
        row={}
        for d in (-1,1):
            for j,pt in follow(h,selected['colour'],frames,raw,cuts,d):
                if anchors.get(j,h['key'])!=h['key']:break
                row[j]=pt
                claims.setdefault(j,set()).add(h['key'])
        proposals[i]=row
    out=[]
    for i,row in proposals.items():
        if not row or len(claims[i])!=1:continue
        a=b=i
        while a-1 in row and len(claims[a-1])==1:a-=1
        while b+1 in row and len(claims[b+1])==1:b+=1
        if b-a<4:continue
        out.append(dict(first=a,last=b,anchor=i,key=anchors[i],points=[row[j] for j in range(a,b+1)],
                        action_eligible=False))
    return out
