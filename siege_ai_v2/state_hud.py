"""Recover anonymous slots from an uninterrupted HUD across broadcast camera cuts."""
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import METRES
from .state_observations import cluster,pairs
from .state_graph import DIRECT,SIDES
from .state_players import slot
from .replay_motion import distance


def read(rows,t,radar):
    series=[]
    for row in rows[5*t:5*t+5]:
        dots=np.asarray(row[2],float).reshape(-1,5)
        team=np.asarray(radar)[dots[:,2:4].argmax(1)] if radar is not None else np.full(len(dots),-1)
        score=dots[:,2:4].max(1)
        is_ball=(dots[:,4]>=180)&(dots[:,4]>score)
        data=np.column_stack([dots[:,:2]*METRES,np.where(is_ball,2,team),
                              np.where(is_ball,dots[:,4],score)])
        series.append(data[(score>=200)|is_ball])
    points=[]
    for group in cluster(series,1.35):
        if len(group)<3:continue
        x,y,s,q=np.median(group,axis=0)
        if q<(185 if s==2 else 215):continue
        if not (12<=x/METRES[0]<=210 and 9<=y/METRES[1]<=119):continue
        points.append([x,y,s,q,len(group)])
    return np.array(points).reshape(-1,5)


def link(left,right,pitch=False):
    """Match distinct markers, checking both directions and both team colours."""
    cost=cdist(left[:,:2],right[:,:2])
    cost[left[:,2,None]!=right[:,2]]=1e4
    matches=pairs(cost,2.25)
    counts=[sum(left[i,2]==s for i,k in matches) for s in (0,1)]
    anonymous=sum(left[i,2]==-1 for i,k in matches)
    if anonymous:
        if anonymous<13:return {},counts
        counts=[int(anonymous),0]
    elif min(counts)<(2 if pitch else 3) or sum(counts)<(6 if pitch else 10):return {},counts
    edges={}
    for i,k in matches:
        other=min(np.delete(cost[i],k).min(initial=1e4),np.delete(cost[:,k],i).min(initial=1e4))
        if other-cost[i,k]<(.9 if anonymous else .48):continue
        edges[i]=k
    return edges,counts


def point(f,j):
    return f['ball'][:3] if j==22 else slot(f,j)[1:4]


def recover(fs,rows,radar,stats):
    weak=[t for t,f in enumerate(fs) if f['live'] and any(point(f,j)[2]==7 for j in range(23))]
    times=sorted({i for t in weak for i in range(max(0,t-14),min(len(fs),t+15)) if fs[i]['live']})
    dots={t:read(rows,t,radar) for t in times}
    follow(fs,dots,weak,stats)


def join_guides(fs,accepted):
    """Reconnect short weak edges to a path before checking its speed.

    An unsupported hold can be many metres from the first visible dot.
    Never move a supported position or use these joins as detection seeds.
    """
    guides={}
    members={}
    for (t,j),(xy,_) in accepted.items():
        if j==22:continue
        for step in (-1,1):
            gap=[]
            end=None
            for h in range(1,6):
                u=t+h*step
                if not 0<=u<len(fs) or not fs[u]['live'] or fs[max(u,u-step)]['cut']:break
                if (u,j) in accepted:
                    end=accepted[u,j][0]
                    break
                p=point(fs[u],j)
                if p[2]!=7:
                    end=p[:2]
                    break
                gap.append(u)
            if not 1<=len(gap)<=4 or distance(xy,point(fs[gap[0]],j))<=2.98:continue
            if end is not None and distance(xy,end)>1.95*(len(gap)+1):continue
            # At an open boundary, hold the nearest reading only if its
            # local path contains a second consecutive reading.
            if end is None:
                v=t-step
                if (v,j) not in accepted or fs[max(t,v)]['cut']:continue
                end=xy
            for h,u in enumerate(gap,1):
                pos=np.round(np.array(xy)+(np.array(end)-xy)*h/(len(gap)+1),3).tolist()
                guides[u,j]=pos
                members[u,j]=gap
    for (u,j),pos in list(guides.items()):
        for k in range(j//11*11,j//11*11+11):
            if k==j:continue
            other=accepted[u,k][0] if (u,k) in accepted else point(fs[u],k)
            if distance(pos,other)<1.1 or ((u,k) in guides and distance(pos,guides[u,k])<1.1):
                # Drop the entire join, so an isolated remainder cannot
                # introduce a new discontinuity.
                for v in members[u,j]:guides.pop((v,j),None)
                break
    return guides


def follow(fs,dots,weak,stats,registration=None,alternate=None):
    pitch=registration is not None or alternate is not None
    times=sorted(dots)
    graph={}
    for t in times:
        if t-1 not in dots:continue
        edges,counts=link(dots[t-1],dots[t],pitch)
        if edges:
            graph[t-1,t]=(edges,counts)
            graph[t,t-1]=({v:k for k,v in edges.items()},counts)
    # A single missing ball reading is bridgeable only between stationary
    # sightings with uninterrupted team registration on both sides.
    synthetic=set()
    for t in times:
        if pitch or (t-1,t) not in graph or (t,t+1) not in graph or np.any(dots[t][:,2]==2):continue
        sides=[np.flatnonzero(dots[u][:,2]==2) for u in (t-1,t+1)]
        if any(len(side)!=1 for side in sides):continue
        l,r=[int(side[0]) for side in sides]
        left,right=dots[t-1][l],dots[t+1][r]
        if np.linalg.norm(left[:2]-right[:2])>.7:continue
        if any(fs[u].get('stop') for u in (t-1,t,t+1)):continue
        k=len(dots[t])
        dots[t]=np.vstack([dots[t],[(left[0]+right[0])/2,(left[1]+right[1])/2,2,0,0]])
        synthetic.add((t,k))
        for u,v in ((t-1,l),(t+1,r)):
            graph[t,u][0][k]=v
            graph[u,t][0][v]=k
    # Seed only from direct observations. Propagation cannot manufacture a new seed.
    seeds={}
    for t in times:
        p=np.array([point(fs[t],j) for j in range(23)])
        cost=cdist(p[:,:2]*METRES,dots[t][:,:2])
        side=np.arange(23)[:,None]//11
        labels=dots[t][:,2]
        cost[(side!=labels)&((labels!=-1)|(side==2))]=1e4
        for j,k in pairs(cost,1.45):
            if (t,k) in synthetic:continue
            if p[j,2] not in DIRECT:continue
            if labels[k]==-1 and np.delete(cost[:,k],j).min(initial=1e4)<cost[j,k]+.9:continue
            if np.delete(cost[j],k).min(initial=1e4)<cost[j,k]+.5:continue
            seeds[t,k]=j
    proposals={}
    for t in weak:
        f=fs[t]
        p=np.array([point(f,j) for j in range(23)])
        for k,r in enumerate(dots[t]):
            if (t,k) in seeds:continue
            side=int(r[2])
            xy=(r[:2]/METRES).round(3).tolist()
            options=[]
            for step in (-1,1):
                u=t;v=k;path=[]
                while (u,u+step) in graph and len(path)<14:
                    edges,counts=graph[u,u+step]
                    if v not in edges:break
                    if side==2 and (fs[u].get('stop') or fs[u+step].get('stop')):break
                    v=edges[v];u+=step
                    hit=dots[u][v]
                    path.append([u,*(hit[:2]/METRES).round(3).tolist(),int(hit[4]),*map(int,counts)])
                    if (u,v) not in seeds:continue
                    a=seeds[u,v]
                    if distance(xy,point(fs[u],a))>2.3*abs(u-t)+.59:break
                    # A cut can permute slot indices. Bind to the stored reference
                    # location, with a separation margin to the next teammate.
                    team=a//11
                    ids=list(range(team*11,min(23,team*11+11)))
                    if any(g['cut'] for g in fs[min(t,u)+1:max(t,u)+1]):
                        dist=sorted((distance(p[j,:2],point(fs[u],a)),j) for j in ids)
                        if dist[0][0]>2.5 or len(dist)>1 and dist[1][0]<dist[0][0]+.65:break
                        j=dist[0][1]
                    else:j=a
                    if p[j,2]!=7:break
                    if side==-1 and any(distance(p[b,:2],xy)<1.35 for b in range(22) if b!=j):break
                    if any(distance(p[b,:2],xy)<1.1 for b in ids if b!=j):break
                    if distance(p[j,:2],xy)>min(10,2.1*len(path)+1.5):break
                    options.append((j,u,a,path))
                    break
            if not options or len({o[0] for o in options})!=1:continue
            j,u,a,path=min(options,key=lambda o:len(o[3]))
            meta=dict(method='hud_path',anchors=[[u,a]],previous=point(f,j),route=path,
                      reading=[*xy,int(r[4]),int(r[3])])
            if alternate is not None:
                meta.update(method='peer_path',alignment=[alternate[i] for i in range(min(t,u),max(t,u)+1)])
            elif pitch:
                meta.update(method='foot_path',registration=registration)
            elif path[0][-1]==0:
                meta['unclassified']=True
            if (t,k) in synthetic:
                meta['bracket']=[(dots[b][graph[t,b][0][k],:2]/METRES).round(3).tolist() for b in (t-1,t+1)]
            proposals.setdefault((t,j),[]).append((xy,meta))
    accepted={key:v[0] for key,v in proposals.items() if len(v)==1}
    while accepted:
        guides=join_guides(fs,accepted)
        bad=set()
        for (t,j),(xy,meta) in accepted.items():
            for u in (t-1,t+1):
                if not 0<=u<len(fs) or not fs[u]['live'] or fs[max(t,u)]['cut']:continue
                q=accepted[u,j][0] if (u,j) in accepted else guides.get((u,j),point(fs[u],j))
                if distance(xy,q)>(7.38 if j==22 else 2.98):bad.add((t,j))
            if j<22 and any((t,k) in accepted and k!=j and distance(xy,accepted[t,k][0])<.9
                            for k in range(j//11*11,j//11*11+11)):bad.add((t,j))
        if not bad:break
        for key in bad:del accepted[key]
    if accepted:
        for (t,j),xy in guides.items():
            p=slot(fs[t],j)
            fs[t].setdefault('guide_join',{})[str(j)]=p[1:3]
            p[1:3]=xy
            stats['guide_join']+=1
    for (t,j),(xy,meta) in accepted.items():
        f=fs[t]
        f.setdefault('reconstruction',{})[str(j)]=meta
        anchors=[meta['anchors'][0][0]]
        if j==22:
            f['ball'][:3]=[*xy,6]
            f['supports']['ball']=anchors
        else:
            p=slot(f,j)
            p[1:4]=[*xy,6]
            f['supports'][SIDES[j//11]][str(p[0])]=anchors
            f.get('uncertain_motion',{}).pop(str(j),None)
        stats[meta['method'] if pitch else ('hud_ball' if j==22 else 'hud_player')]+=1
