"""Follow coloured camera markers after calibration with opposing discs alone."""
from collections import Counter,defaultdict
import numpy as np
from .anonymous_projection import learn,infer
from .replay_motion import distance,between
from .hud_recovery import links


def project(marks,rows,frames,live,cuts):
    if not len(marks)==len(rows)==len(frames)==len(live):raise ValueError('Different camera timeline')
    feet=[]
    masks=[]
    for group,row,fr in zip(marks,rows,frames):
        feet.append([[x,y,h,q,int(k==1),1] for k,q,x,y,h,*_ in group if k==1 or k>=4])
        discs={tuple(p[:2]) for p in fr[1] if p[3]>=190}
        masks.append(np.array([tuple(p[:2]) in discs for p in row],dtype=bool))
    stop=min(2700,len(rows)//2)
    model=learn(feet,rows,live,stop,masks)
    if not model or model['side']!=1:return
    points,geo=infer(feet,rows,live,cuts,model,masks)
    return points,model


def chains(points,cuts):
    prev=np.empty((0,2))
    active={}
    for i,group in enumerate(points):
        cur=np.asarray(group).reshape(-1,2)
        nxt={}
        if i not in cuts:
            for a,b in links(prev,cur,4.2):
                run=active.pop(a)
                run.append(group[b])
                nxt[b]=run
        for run in active.values():
            if len(run)>=4:yield i-len(run),run
        for j,p in enumerate(group):
            if j not in nxt:nxt[j]=[p]
        active=nxt
        prev=cur
    for run in active.values():
        if len(run)>=4:yield len(points)-len(run),run


def offers(points,frames,cuts,existing):
    bounds={}
    occupied=defaultdict(list)
    for i,fr in enumerate(frames):
        for x,y,k,q in fr[0]:bounds.setdefault(k,[i,i])[1]=i
    used=set()
    for w in existing:
        if w['side']!=0:continue
        used.update(((w['src'],1),(w['dst'],-1)))
        for j,p in enumerate(w['points'],w['end']+1):occupied[j].append(p)
    for start,run in chains(points,cuts):
        tags=[]
        for i,p in enumerate(run,start):
            near=[q for q in frames[i][0] if distance(p,q)<2.1]
            if len(near)==1 and near[0][3]>=190 and distance(near[0],p)<=1.25:
                tags.append(near[0][2])
            elif (near or len(frames[i][0])+len(occupied[i])>=11 or
                  any(distance(q,p)<2 for q in occupied[i])):tags.append(-1)
            else:tags.append(None)
        for j,k in enumerate(tags):
            if k is None or k<0:continue
            for d in (-1,1):
                if (k,d) in used or bounds[k][int(d==1)]!=start+j:continue
                if not 0<=j-d<len(tags) or tags[j-d]!=k:continue
                samples=[]
                u=j+d
                while 0<=u<len(run) and tags[u] is None and len(samples)<18:
                    samples.append((start+u,run[u]))
                    u+=d
                if len(samples)<3:continue
                if 0<=u<len(run) and tags[u]==-1:continue
                if 0<=u<len(run) and tags[u] is not None and d<0:continue
                dst=None
                if 0<=u<len(run) and tags[u] is not None:
                    dst=tags[u]
                    if (dst,-1) in used or bounds[dst][0]!=start+u or u+1>=len(run) or tags[u+1]!=dst:continue
                def anchor(t,key):
                    return next(p[:2] for p in frames[start+t][0] if p[2]==key)
                seq=[anchor(j,k)]+[p for _,p in samples]+([anchor(u,dst)] if dst is not None else [])
                if any(distance(p,q)>2.1 for p,q in zip(seq,seq[1:])):continue
                if any(distance(b,between(a,c,.5))>1 for a,b,c in zip(seq,seq[1:],seq[2:])):continue
                yield dict(key=k,direction=d,anchor=start+j,dst=dst,first=min(i for i,_ in samples),
                           points=[p for _,p in sorted(samples)])


def recover(points,frames,cuts,existing=()):
    candidates=list(offers(points,frames,cuts,existing))
    counts=Counter((w['key'],w['direction']) for w in candidates)
    counts.update((w['dst'],-1) for w in candidates if w['dst'] is not None)
    taken=defaultdict(list)
    for w in existing:
        if not w['side']:
            for i,p in enumerate(w['points'],w['end']+1):taken[i].append(p)
    keep=[]
    for w in candidates:
        if counts[w['key'],w['direction']]!=1 or w['dst'] is not None and counts[w['dst'],-1]!=1:continue
        seq=list(enumerate(w['points'],w['first']))
        if any(len(frames[i][0])+len(taken[i])>=11 or any(distance(p,q)<2 for q in taken[i]) for i,p in seq):continue
        for i,p in seq:taken[i].append(p)
        keep.append(w)
    return keep


def validate(points,rows,live,cuts,stop):
    """Test held-out triangles with same-time, delayed and wrong-team controls."""
    from .anonymous_projection import match
    stats=Counter()
    for i in range(stop+9,len(rows)-9):
        if not points[i] or any(j in cuts or not live[j] for j in range(i-9,i+10)):continue
        groups=[]
        for t,k in ((i,2),(i-9,2),(i+9,2),(i,3)):
            row=rows[t]
            groups.append(row[row[:,k]>=215,:2].astype(float))
        if not all(6<=len(g)<=11 for g in groups):continue
        stats['frames']+=1
        stats['tested']+=len(points[i])
        for name,g in zip(('aligned','earlier','later','opposing'),groups):
            stats[name]+=len(match(np.asarray(points[i]),g,3)[0])
    if (stats['frames']>=60 and stats['tested']>=200 and stats['aligned']>=.72*stats['tested']
            and stats['aligned']>=3*max(stats['earlier'],stats['later'],stats['opposing'])):
        return dict(stats)


def build(marks,rows,solo,live,cuts):
    if (solo.get('analysis_eligible') is not False or solo.get('layout')!='triangles' or
            solo.get('fps')!=6 or len(rows)<1200):return
    frames=solo['frames']
    result=project(marks,rows,frames,live,cuts)
    if not result:return
    points,model=result
    stats=validate(points,rows,live,cuts,model['stop'])
    if not stats:return
    paths=recover(points,frames,cuts,solo.get('contrast',()))
    if paths:return dict(paths=paths,checks=stats,model=model,analysis_eligible=False)
