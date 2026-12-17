"""Anonymous display continuations observed on the other Clubs broadcast."""
from collections import defaultdict
from .replay_motion import distance,between
from .solo_radar import chains
from .view_pair import paired_time


def register(period,rows,shift,offset):
    """The other feed uses the reverse team order and a translated HUD."""
    out={}
    first=round((period['start']-offset)*6)
    if abs(offset+first/6-period['start'])>.02:raise ValueError('Unaligned primary clock')
    for j,row in enumerate(rows):
        if paired_time([period],period['start']+j/6) is None:continue
        groups=[]
        for c in (3,2):
            pts=[(int(p[0])+shift[0],int(p[1])+shift[1],int(p[c])) for p in row if p[c]>=160]
            groups.append([p for p in pts if 13<=p[0]<=210 and 10<=p[1]<=118] if 1<=len(pts)<=11 else [])
        out[first+j]=groups
    return out


def runs(peer,side,n,cuts,live):
    rows=[peer[i][side] if live[i] and i in peer else [] for i in range(n)]
    bounds=sorted({0,n}|{i for i in cuts if 0<i<n})
    for a,b in zip(bounds,bounds[1:]):
        for run in chains(rows[a:b]):
            if len(run)>=5:yield {a+i:p for i,p in run.items()}


def supplement(solo,peer,live,cuts,raw):
    """Unassigned paths from the other view. No continuation of a jersey or name."""
    from .weak_paths import weak_points
    frames=solo['frames']
    if not len(raw)==len(frames)==len(live):raise ValueError('Different source lengths')
    keep=[]
    for side in range(2):
        peaks=weak_points(raw,side)
        occupied=[list(f[side]) for f in frames]
        for w in solo.get('contrast',()):
            if w['side']==side:
                for i,p in enumerate(w['points'],w['end']+1):occupied[i].append(p)
        proposals=[]
        for run in runs(peer,side,len(frames),cuts,live):
            evidence=set()
            anchors=set()
            gaps=[]
            gap=[]
            prev=None
            for i,p in run.items():
                close=[q for q in peaks[i] if distance(p,q)<2]
                if len(close)==1 and distance(p,close[0])<=1.35:evidence.add(i)
                near=[q for q in occupied[i] if distance(p,q)<2.5]
                if len(near)==1 and len(near[0])==4 and near[0][3]>=145 and distance(p,near[0])<=1.35:
                    anchors.add(i)
                clear=(not near and len(occupied[i])<11 and p[2]>=180)
                if gap and (not clear or distance(p,prev)>2.35 or
                        len(gap)>1 and distance(prev,between(run[i-2][:2],p[:2],.5))>1.1):
                    gaps.append(gap)
                    gap=[]
                if clear:gap.append(i)
                prev=p
            gaps.append(gap)
            for gap in gaps:
                if len(gap)<3:continue
                a,b=gap[0],gap[-1]
                before=a-1 in anchors and a-2 in anchors
                after=b+1 in anchors and b+2 in anchors
                support=len(evidence.intersection(gap))
                if not (before or after or support>=.6*len(gap)):continue
                checks=[*gap]
                if before:checks.extend([a-2,a-1])
                if after:checks.extend([b+1,b+2])
                # A blank primary HUD provides no local confirmation. Require both
                # flanks on this same continuous peer path before crossing it.
                backed={i for i in checks if i in evidence or i in anchors}
                def supported_at(i):
                    if any(i-9<=j<i for j in backed) and any(i<j<=i+9 for j in backed):return True
                    return bool(peaks[i]) and any(abs(i-j)<=4 for j in backed)
                if not all(map(supported_at,gap)):continue
                hits=sum(i in evidence or i in anchors for i in checks)
                if hits<3:continue
                def mistimed(dt):
                    return sum(any(distance(run[i],q)<=1.35 for q in peaks[i+dt])
                               for i in checks if 0<=i+dt<len(peaks))
                if hits<2*max(mistimed(-9),mistimed(9)):continue
                pts=[list(run[i][:2]) for i in gap]
                proposals.append(dict(first=a,side=side,points=pts,support=support,before=before,after=after))
        pending=defaultdict(list)
        for w in proposals:
            for i,p in enumerate(w['points'],w['first']):pending[i].append(p)
        for w in proposals:
            if any(len(pending[i])+len(occupied[i])>11 or any(q is not p and distance(p,q)<2.3 for q in pending[i])
                   for i,p in enumerate(w['points'],w['first'])):continue
            keep.append(w)
    return stable_edges(frames,solo.get('contrast',()),keep,live,cuts)


def stable_edges(frames,contrast,paths,live,cuts):
    """Reject playback additions that create a new isolated dip in a team's count."""
    counts=[[len(g) for g in fr] for fr in frames]
    for w in contrast:
        for i in range(w['end']+1,w['start']):counts[i][w['side']]+=1
    def loss(i,k):
        if not (0<i<len(frames)-1 and i not in cuts and i+1 not in cuts and all(live[i-1:i+2])):return 0
        return max(0,min(counts[i-1][k],counts[i+1][k])-counts[i][k])
    chosen=[]
    for w in sorted(paths,key=lambda v:-len(v['points'])):
        a,k=w['first'],w['side']
        b=a+len(w['points'])
        old=loss(a-1,k),loss(b,k)
        for t in range(a,b):counts[t][k]+=1
        if loss(a-1,k)>old[0] or loss(b,k)>old[1]:
            for t in range(a,b):counts[t][k]-=1
        else:chosen.append(w)
    return sorted(chosen,key=lambda w:w['first'])


def capture(url,pair,shift,offset,n,heartbeat):
    """Stream only the registered periods. Do not retain video or archive tokens."""
    from pathlib import Path
    import torch
    from .temporal_radar import TemporalRadar
    from .pair_shapes import infer
    from .adapt_temporal import crops
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<512*1024**2:return {}
    net=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
    net.load_state_dict(torch.load(Path(__file__).with_name('models')/'pair-discs-v1.pt',
                                   weights_only=True,map_location='cpu'))
    peer={}
    for period in pair['periods']:
        seconds=int(period['end']-period['start'])
        if not 32<=seconds<=900:raise ValueError('Unusable interval')
        t=round(period['start']+period['delta'],3)
        rows=[]
        batch=[]
        for img in crops(url,t,seconds,hz=6,preroll=True):
            if not batch:batch.append(img)
            batch.append(img)
            if len(batch)==98:
                rows.extend(infer(net,batch,heartbeat)[1:-1])
                del batch[:-2]
        if len(batch)>1:rows.extend(infer(net,batch+[batch[-1]],heartbeat)[1:-1])
        if len(rows)!=seconds*6:raise ValueError('Partial secondary period')
        registered=register(period,rows,shift,offset)
        if not registered or min(registered)<0 or max(registered)>=n or peer.keys()&registered.keys():
            raise ValueError('Secondary clock conflict')
        peer.update(registered)
    return peer

