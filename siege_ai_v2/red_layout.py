"""An opening palette identifies the discs but does not establish opponent shape."""
from .solo_radar import red_votes


def needs_probe(scanner,solo):
    if not scanner.opening:return True
    if scanner.triangles:return False
    if solo.layout=='discs':return True
    if not solo.probing:return False
    if getattr(solo,'checked_opening',False):return True
    solo.checked_opening=True
    # Regular white triangles are already represented by the classic model.
    return sum(sum(k==1 and q>=.84 for x,y,k,q in row)>=7 for row in scanner.rows[-48:])<3


def attach(symbols,solo,n):
    if not solo.enabled or solo.layout!='discs':return
    rows=solo.finish(n)
    if not rows or len(rows)!=len(symbols['rows']):return
    normal=sum(sum(k==1 and q>=.84 for x,y,k,q in row)>=7 for row in symbols['rows'])
    red=red_votes(rows)
    if red<max(55,5*normal):return
    symbols['red_shapes']=rows
    symbols['anonymous_shapes']=rows
    symbols['shape_layout']='discs'
    symbols['red_votes']=[normal,red]


def split(row):
    # Model evidence and red contrast must agree. Keep the 11 strongest
    # foreground peaks because compressed HUD lines can yield small extras.
    players=[]
    opponents=[]
    for p in row.tolist():
        if p[3]>=180 and p[12]-p[11]>=18 and p[12]-p[10]>=13:opponents.append(p)
        if p[2]>=175:players.append(p)
    return players,sorted(opponents,key=lambda p:-p[3])[:11]


def clean(classic,red):
    from math import hypot
    from collections import Counter
    if len(classic)!=len(red):raise ValueError('Different HUD timelines')
    out=[]
    for row,shapes in zip(classic,red):
        players,opponents=split(shapes)
        dots=[[p[0],p[1],1,round(p[3]/255,3)] for p in opponents]
        stripes=Counter((y,k) for x,y,k,q in row if k>=4 and q>=.75)
        for x,y,k,q in row:
            if k in (2,3):
                dots.append([x,y,k,q])
                continue
            if k<4 or q<.58:continue
            if any(hypot(p[0]-x,p[1]-y)<=2.25 for p in opponents):continue
            minimum=245 if stripes[y,k]>=3 else 175
            if not any(p[2]>=minimum and hypot(p[0]-x,p[1]-y)<=2.25 for p in players):continue
            dots.append([x,y,k,q])
        out.append(dots)
    return out


def filter_peaks(row,opponents,regular):
    import numpy as np
    # A red triangle can be classified as orange, pink or a ball. Remove
    # conflicting centres before the temporal solver or camera registration.
    keep=row[:,3]<180
    if opponents:
        xy=np.asarray([p[:2] for p in opponents],dtype=np.int32)
        d=row[:,None,:2].astype(np.int32)-xy[None,:,:]
        keep &= (d[:,:,0]**2+d[:,:,1]**2>5).all(axis=1)
    result=row[keep]
    if regular and opponents:
        result=np.concatenate((np.asarray(opponents,dtype=np.uint8),result))[:56]
    return result


def apply(symbols):
    from .lineup_tracking import colored_opening,kickoff
    rows=symbols.get('rows')
    red=symbols.get('red_shapes')
    if not rows or not red or len(rows)!=len(red) or symbols.get('red_applied'):return False
    if symbols.get('layout','circles')!='circles':return False
    start=kickoff(rows) or colored_opening(rows)
    if not start:return False
    candidate=clean(rows,red)
    new=kickoff(candidate) or colored_opening(candidate)
    if not new or start!=new:return False
    updates={}
    for key in ('paired','interleaved'):
        if not symbols.get(key):continue
        if len(symbols[key])!=2*len(rows):return False
        updates[key]=[]
    if updates:
        for i,r in enumerate(red):
            _,opponents=split(r)
            for key,filtered in updates.items():
                for j in (0,1):
                    filtered.append(filter_peaks(symbols[key][2*i+j],opponents,j==1))
    symbols.update(updates,rows=candidate,red_applied=True)
    return True

