"""Identify repeat colour confusions within a single broadcast."""
from collections import Counter,defaultdict
from .replay_motion import distance
from .marker_witness import timing,aligned


def nearby(row,point):
    return [p for p in row.tolist() if p[2]>=150 and p[2]>max(p[3:6]) and distance(p,point)<1.5]


def learn(tr,cam,rows):
    # Only train the confusion counts on original dots that agree with the
    # overhead marker position. Estimates and missing intervals cannot vote.
    counts=defaultdict(Counter)
    sections=defaultdict(set)
    for t,f in enumerate(tr['frames']):
        for k,x,y,_,q in f['team']:
            if q<.8:continue
            p=cam.get(k,{}).get(t)
            if not p or p[2]<.75 or distance(p,(x,y))>1.3:continue
            hits=nearby(rows[2*t+1],p)
            if len(hits)!=1 or hits[0][7]<150:continue
            j=hits[0][6]
            counts[k][j]+=1
            sections[k,j].add(t//60)
    pairs={}
    for k,c in counts.items():
        total=sum(c.values())
        if c[k]<60:continue
        for j,n in c.items():
            if k!=j and n>=30 and n>=.1*total and len(sections[k,j])>=4:
                pairs[k,j]=(n,total)
    return pairs


def check_tracks(tr,cam,rows,live,cuts,labels):
    """Withhold a wrong identity only when both roles are visible apart repeatedly."""
    if tr['fps']!=6 or len(rows)!=2*len(tr['frames']) or len(live)!=len(tr['frames']):return
    pairs=learn(tr,cam,rows)
    frames=tr['frames']
    cuts=set(cuts)
    scores=timing(tr,[v[:,:8] for v in rows[1::2]])
    suspects=defaultdict(list)
    for t,f in enumerate(frames):
        if not live[t]:continue
        for dot in f['team']:
            k,x,y,seg,q=dot
            p=cam.get(k,{}).get(t)
            if not p or p[2]<.72 or distance(p,(x,y))<6:continue
            other=[j for j,path in cam.items() if j!=k and t in path and path[t][2]>=.75
                   and distance(path[t],(x,y))<1.4]
            if len(other)!=1:continue
            peaks=nearby(rows[2*t+1],p)
            if len(peaks)!=1:continue
            j=peaks[0][6]
            if j!=k and (k,j) not in pairs:continue
            if j!=k and not any(r[0]==j and r[4]>=.7 and distance(p,r[1:3])>5 for r in f['team']):continue
            suspects[k,seg,other[0]].append((t,dot))
    held=[]
    for (k,seg,other),reads in suspects.items():
        if len(reads)<2:continue
        a,b=reads[0][0],reads[-1][0]
        if b-a>12 or not aligned(scores,a,b):continue
        if any(t in cuts or not live[t] for t in range(a,b+1)):continue
        evidence=[i for i,_ in reads]
        selected=[]
        for t in range(max(a-3,0),min(b+4,len(frames))):
            if any(not live[u] or (u>min(a,t) and u in cuts) for u in range(min(a,t),max(b,t)+1)):continue
            dot=next((r for r in frames[t]['team'] if r[0]==k and r[3]==seg),None)
            if not dot:continue
            p=cam[k].get(t)
            if p and distance(dot[1:3],p)<6:continue
            if t not in evidence:
                if not any(abs(t-i)<=3 and distance(dot[1:3],r[1:3])<1.1+2*abs(t-i) for i,r in reads):continue
                if not p or p[2]<.65:
                    # At a gap in both overhead tracks, only use an adjacent
                    # sighting of the competing player with the target far away.
                    if not any(u in cam[other] and u in cam[k] and cam[other][u][2]>=.8
                               and distance(dot[1:3],cam[other][u])<1.5
                               and distance(dot[1:3],cam[k][u])>8
                               for u in (t-1,t+1) if min(a,t)<=u<=max(t,b)):continue
            selected.append((t,dot))
        if len(selected)<2:continue
        held.append(dict(symbol=k,other=other,left=selected[0][0]-1,right=selected[-1][0]+1,
                         readings=selected,support=evidence,reason='teammate'))
    owners=Counter((i,h['symbol']) for h in held for i,_ in h['readings'])
    held=[h for h in held if all(owners[i,h['symbol']]==1 for i,_ in h['readings'])]
    for h in held:
        for i,p in h['readings']:
            frames[i]['team'].remove(p)
            tr['counts'][labels[h['symbol']]]-=1
    if held:tr['rejected_tracks']=held+tr.get('rejected_tracks',[])
    return held


def camera_votes(tr,cam,rows):
    """For a camera-confirmed ambiguity, require the rival colour elsewhere."""
    pairs=learn(tr,cam,rows)
    if not pairs:return rows,cam,[]
    result=list(rows)
    adjusted={k:dict(p) for k,p in cam.items()}
    votes=[]
    for (k,j),(count,total) in pairs.items():
        for t,p in cam[k].items():
            if p[2]<.75:continue
            known=tr['frames'][t]['team']
            if any(r[0]==k or distance(r[1:3],p)<1.6 for r in known):continue
            if not any(r[0]==j and r[4]>=.7 and distance(r[1:3],p)>5 for r in known):continue
            idx=2*t+1
            row=rows[idx]
            choices=[i for i,r in enumerate(row.tolist()) if r[2]>=175 and distance(p,r)<1.5]
            if len(choices)!=1:continue
            i=choices[0]
            if row[i,6]!=j or row[i,7]<185:continue
            xy=row[i,:2].tolist()
            if any(l!=k and t in path and distance(xy,path[t])<distance(xy,p)+1.2
                   for l,path in cam.items()):continue
            if result[idx] is row:result[idx]=row.copy()
            result[idx][i,6]=k
            adjusted[k][t]=[round(.4*p[0]+.6*int(row[i,0]),3),round(.4*p[1]+.6*int(row[i,1]),3),p[2]]
            votes.append((t,k,j,count,total))
    return result,adjusted,votes
