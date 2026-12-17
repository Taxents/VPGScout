"""Keep observed kickoff rings in the display until the player colours appear."""
from .replay_motion import distance,between
from .trajectory import merge
from .short_motion import crossing


def ball(rows,a,b):
    # Both phases must show a single high-confidence ball and agree on its motion.
    hits={}
    prev=None
    for j in range(2*a,2*b+2):
        dots=[p[:2] for p in rows[j].tolist() if p[4]>=220]
        if len(dots)!=1:return {}
        if prev is not None and distance(dots[0],prev)>3.6:return {}
        prev=dots[0]
        if j%2:hits[j//2]=prev
    if distance(hits[a],(111,64))>10:return {}
    return hits


def follow(slot,rings,a,b,frames,blocked,live,cuts,rows):
    k=slot.get('symbol')
    if not k or slot.get('margin',0)<4 or slot.get('reads',0)<2:return
    if slot.get('clear',0)<2:return
    pos=slot['point']
    marks={}
    for i in range(a,b):
        last=max(marks,default=a)
        radius=min(4.,.6+1.6*(i-last))
        nearby=[p for p in rings[i] if distance(p,pos)<=radius]
        if len(nearby)>1:return
        if not nearby:
            if i==a or i-last>4:return
            if i-last>1 and not any(p[4]>=220 and distance(pos,p)<5 for p in rows[2*i+1].tolist()):return
            continue
        pos=nearby[0]
        marks[i]=pos
    if b-1 not in marks or len(marks)<max(3,(b-a)*.55):return
    # The first proper track must start at the reveal or one sample later.
    # Require two more matching colour observations, never a formation guess.
    def dot(i):
        hits=[p for p in frames[i]['team'] if p[0]==k]
        if len(hits)==1:return hits[0]
    end=b if dot(b) else b+1
    if end+2>=len(frames):return
    if any(not live[i] or (i>a and i in cuts) or (i,k) in blocked for i in range(a,end+3)):return
    track=[dot(i) for i in range(end,end+3)]
    if not all(track) or len({p[3] for p in track})!=1 or min(p[4] for p in track)<.65:return
    anchor=track[0]
    if distance(pos,anchor[1:3])>1.8*(end-b+1):return
    if not any(p[6]==k and p[7]>=205 and distance(p,pos)<1.9 for p in rows[2*b+1].tolist()):return
    samples=[]
    pairs=list(marks.items())+[(end,anchor[1:3])]
    for (i,p),(j,q) in zip(pairs,pairs[1:]):
        if distance(p,q)>1.9*(j-i):return
        for t in range(i,j):
            xy=between(p,q,(t-i)/(j-i))
            if t not in marks and any(distance(xy,other)<2.1 for other in rings.get(t,[])):return
            samples.append((t,xy))
    return dict(symbol=k,left=a,right=end,segment=anchor[3],end_segment=anchor[3],
                ticks=list(marks),hz=6,samples=samples,method='kickoff rings')


def recover(tr,m,rows,live,blocked):
    if tr.get('opening_mode')!='rings' or not tr.get('slots'):return
    frames=tr['frames']
    if (len(rows)!=2*len(frames) or len(live)!=len(frames) or tr['fps']!=6
            or m.get('analysis_eligible') is not False or 'opening_windows' in m):
        raise ValueError('Different opening timeline')
    a=round((tr['opening_s']-tr['start'])*6)
    if a<0 or a+4>=len(frames):return
    rings={}
    for i in range(a,min(a+19,len(frames))):
        dots=[p[:2] for p in rows[2*i+1].tolist() if p[5]>=215]
        if len(dots)<8:break
        if len(dots)>11:return
        rings[i]=dots
    b=a+len(rings)
    if not 3<=b-a<=18 or b>=len(frames) or len(rings[a])!=11:return
    if len({s.get('symbol') for s in tr['slots'] if s.get('symbol')})<8:return
    cuts=set(m['boundaries'])
    veto=blocked|{(int(i),p['symbol']) for i,g in m.get('marker_conflicts',{}).items() for p in g}
    from collections import Counter
    seeds=Counter(tuple(s['point']) for s in tr['slots'] if s.get('point'))
    roles=Counter(s.get('symbol') for s in tr['slots'])
    attempts=[]
    for slot in tr['slots']:
        if not slot.get('point') or seeds[tuple(slot['point'])]!=1 or roles[slot.get('symbol')]!=1:continue
        w=follow(slot,rings,a,b,frames,veto,live,cuts,rows)
        if w:attempts.append(w)
    # Ring identities are ambiguous if two proposed tracks touch between samples.
    conflict=set()
    for j,w in enumerate(attempts):
        for h,v in enumerate(attempts[:j]):
            seq=list(zip(w['samples'],v['samples']))
            if any(crossing(p,q,r,s) for ((_,p),(_,r)),((_,q),(_,s)) in zip(seq,seq[1:])):
                conflict.update((j,h))
    attempts=[w for j,w in enumerate(attempts) if j not in conflict]
    if len(attempts)<6:return
    kept=merge(tr,m,attempts)
    for s in m['spans'][len(m['spans'])-len(kept):]:
        s.update(first_fill=a,last_fill=s['right']-1,marked=s['ticks'])
    m['opening_windows']=len(kept)
    if len(kept)<6:return
    hits=ball(rows,a,b)
    if not hits or not frames[b]['ball'] or distance(frames[b]['ball'],hits[b])>1:return
    added=[]
    for i in range(a,b):
        row=m['fills'].get(i)
        if row and not row.get('ball') and not frames[i]['ball'] and i not in m.get('ball_conflicts',{}):
            row['ball']=hits[i]
            added.append(i)
    m['opening_ball']=added
    for i in added:
        m['spans'].append(dict(kind='ball',key=0,left=i,right=i,method='kickoff ball',hz=12,
            ticks=[2*i,2*i+1],flank_checked=False))
    m['counts']['ball']=m['counts'].get('ball',0)+len(added)
