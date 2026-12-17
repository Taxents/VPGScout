"""Recognize the wide view before a near-right corner camera.

A penalty mark can be classified as the ball just as the radar fades.
Require views of the taker beyond the goal line from both broadcasts,
a unique vacant attacking slot, and a subsequent dedicated corner camera.
"""
import numpy as np
from .replay_motion import distance


def evidence(rows,t):
    lines=[]
    for x,y,r,b in rows[5*t+2][4] or []:
        if b-y>=300 and b>=430 and .09<(r-x)/(b-y)<.78 and r>580:
            lines.append([x,y,r,b])
    bodies=[]
    for u,v,h,q,blue,green,red in rows[5*t+2-t%2][3] or []:
        if 600<u<940 and 395<v<510 and 37<h<60 and q>=.68 and red>blue+30:
            bodies.append([u,v,h,q,blue,green,red])
    if not lines or len(bodies)!=1:return
    return [lines,bodies[0]]


def outside(reading):
    if not reading:return False
    lines,body=reading
    u,v,h,q,blue,green,red=body
    if not (600<u<940 and 395<v<510 and 37<h<60 and q>=.68 and red>blue+30):return False
    if not lines or not all(b-y>=300 and b>=430 and .09<(r-x)/(b-y)<.78 and r>580
                            for x,y,r,b in lines):return False
    boundary=float(np.median([x+(r-x)*(v-y)/(b-y) for x,y,r,b in lines]))
    return .65*h<u-boundary<2.35*h


def confirmed(fs,a,b,side,j,proof,previous):
    if not (10<=b-a<=24 and len(proof)==len(previous)==b-a):return False
    if not fs[a]['cut'] or not fs[b]['cut'] or any(f['cut'] for f in fs[a+1:b]):return False
    if not all(f['live'] and not f.get('stop') for f in fs[a:b+1]):return False
    right=fs[b]
    if not right.get('kick_body') or right['kick_body'][0]!=side:return False
    goal,first,last,count=right['kick_view']
    if goal!=208 or not b<=first<=b+2 or count<12 or last>=len(fs):return False
    if not all(f.get('kick_view')==right['kick_view'] for f in fs[b:last+1]):return False
    if not all(p[2] in (4,6,7) and distance(p,(188,64))<=5 for p in previous):return False
    if not any(p[2]==4 for p in previous):return False
    if any(distance(p[1:3],(207,116))<6 for f in fs[a:b]
           for k,p in enumerate(f[side]) if k!=j):return False
    hits=[i for i,pair in enumerate(proof) if all(outside(r) for r in pair) and len(pair)==2]
    if len(hits)<5 or hits[0]>8 or hits[-1]<b-a-5:return False
    if max(np.diff(hits))>2:return False
    return all(np.linalg.norm(np.ptp([proof[i][k][1][:2] for i in hits],axis=0))<30
               for k in (0,1))


def recover(fs,rows,alternate,stats):
    if alternate is None:return
    for b,f in enumerate(fs):
        if not f.get('kick_body') or not f['cut'] or not f.get('kick_view'):continue
        side=f['kick_body'][0]
        a=b-1
        while a>0 and b-a<=24 and fs[a]['live'] and not fs[a]['cut']:a-=1
        if not 10<=b-a<=24 or not all(r['live'] for r in fs[a:b]):continue
        available=[j for j in range(11) if all(r[side][j][3]==7 for r in fs[a:b])]
        if len(available)!=1:continue
        j=available[0]
        marker=j+(11 if side=='other' else 0)
        if any('fade' in r or r.get('flight3d') or
               any(str(k) in r.get(field,{}) for field in ('reconstruction','two_sided')
                   for k in (marker,22)) for r in fs[a:b]):continue
        proof=[[evidence(rows,t),evidence(alternate,t)] for t in range(a,b)]
        previous=[r['ball'][:] for r in fs[a:b]]
        if not confirmed(fs,a,b,side,j,proof,previous):continue
        fs[a]['flag_evidence']=proof
        for r in fs[a:b]:
            p=r[side][j]
            r['flag_setup']=[a,b,side,j,p[1:4],r['ball'][:],r['supports'].get('ball',[])]
            p[1:4]=[207,119,6]
            r['ball']=[207,116,6]
            r['supports']['ball']=f['kick_view'][1:3]
            r['supports'][side][str(p[0])]=f['kick_view'][1:3]
            if 'motion30' in r:r['motion30']=[v for v in r['motion30'] if v[0] not in (22,marker)]
            stats['flag_setup']+=1


def verify(fs,t):
    a,b,side,j,old,ball,_=fs[t]['flag_setup']
    assert a<=t<b and old[2]==7
    if t==a:
        previous=[r['flag_setup'][5] for r in fs[a:b]]
        assert confirmed(fs,a,b,side,j,fs[a]['flag_evidence'],previous)
        assert all(r['flag_setup'][:4]==[a,b,side,j] for r in fs[a:b])
    assert fs[t][side][j][1:4]==[207,119,6] and fs[t]['ball']==[207,116,6]
    return j+(11 if side=='other' else 0)
