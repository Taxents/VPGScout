"""Independently register a dense second broadcast, including clock gaps.

The scoreboard anchors bind the two sources. Transfer outside these anchors
requires agreement of moving players in the two broadcasts.
"""
import numpy as np
from scipy.spatial.distance import cdist
from .state_geometry import METRES,ORIGIN,pose
from .state_observations import pairs
from .state_graph import tensor
from .state_transfer import feet
from .state_hud import read,point
from .anonymous_projection import calibrate,refine
from .field_registration import DEFAULT


def binding(d,secondary):
    if not secondary or secondary.get('fps')!=6:return
    if (secondary.get('mid'),secondary.get('primary'),secondary.get('start'))!=(d['id'],d['vod'],d['start']):
        raise ValueError('Wrong dense peer')
    if not str(secondary.get('vod')).isdigit() or str(secondary['vod'])==str(d['vod']):
        raise ValueError('Invalid dense peer')
    periods=secondary.get('periods',[])
    shift=secondary.get('shift')
    # Incomplete clock evidence must not disable the primary dense pass.
    def numeric(v):
        return type(v) in (int,float) and np.isfinite(float(v))
    if not isinstance(periods,(list,tuple)) or len(periods)<2:return
    if not isinstance(shift,(list,tuple)) or len(shift)!=2:return
    if not all(numeric(v) and abs(v)<=10 for v in shift):return
    if not all(isinstance(p,dict) and numeric(p.get('delta')) and
               numeric(p.get('support')) and p['support']>=10 for p in periods):return
    deltas=[p['delta'] for p in periods]
    if max(deltas)-min(deltas)>.12:return
    start=d['start']+float(np.median(deltas))
    if start<0:return
    return dict(vod=secondary['vod'],start=start,frames=d['frames'])


def bodies(rows,t):
    body=np.array(rows[5*t+2-t%2][3]).reshape(-1,7)
    return body[body[:,3]>.56]


def solve_camera(body,players,model):
    ids=np.flatnonzero(np.isfinite(players[:,0]))
    if min(len(ids),len(body))<7:return
    fit=calibrate(body[:,:2],players[ids]/METRES+ORIGIN,**model,max_points=32)
    if not fit or fit['n']<7 or fit['mean']>1.3:return
    return fit


def lens_and_kits(rows,x):
    fits=[]
    for t in range(0,len(rows)//5,4):
        fit=solve_camera(bodies(rows,t),x[t,:22],DEFAULT)
        if fit:fits.append(fit)
        if len(fits)>=120:break
    if len(fits)<20:return None,None
    model=refine(fits) or DEFAULT
    kits=[[],[]]
    for t in range(0,len(rows)//5,12):
        body=bodies(rows,t)
        p=x[t,:22]
        fit=solve_camera(body,p,model)
        if not fit:continue
        cam=pose(model,(fit['scale'],fit['origin'],fit['n'],fit['mean']))
        if cam is None:continue
        ids=np.flatnonzero(np.isfinite(p[:,0]))
        for i,j in pairs(cdist(cam.ground(body[:,:2]),p[ids]),1.2):
            kits[ids[j]//11].append(body[i,4:])
    if min(map(len,kits))<40:return None,None
    colours=np.array([np.median(side,axis=0) for side in kits])
    if np.linalg.norm(colours[0]-colours[1])<45:return None,None
    return model,colours


def alignment(known,candidates):
    ids=np.flatnonzero(np.isfinite(known[:,0]))
    if not len(ids) or not len(candidates):return 0,0
    hits=pairs(cdist(known[ids]+ORIGIN*METRES,candidates[:,:2]),1.55)
    return sum(ids[i]//11==candidates[j,2] for i,j in hits),len(hits)


def observe(fs,rows,shift,weak=None):
    x=tensor(fs)
    model,kit=lens_and_kits(rows,x)
    if not model:return {},{},{},dict(reason='No reliable kit and lens fit')
    if weak is None:
        weak=[t for t,f in enumerate(fs) if f['live'] and any(point(f,j)[2]==7 for j in range(23))]
    times=sorted({u for t in weak for u in range(max(t-16,0),min(t+17,len(rows)//5)) if fs[u]['live']})
    regs={};dots={};cams={}
    for t in times:
        hud=read(rows,t,[1,0])
        hud=hud[hud[:,2]!=2]
        hud[:,:2]+=np.array(shift)*METRES
        q=x[t,:22]
        # Fit only to independently anchored players. Secondary dots can extend
        # a camera fit after team orientation has been verified against primary.
        n,total=alignment(q,hud)
        fit=solve_camera(bodies(rows,t),q,model)
        out=np.empty((0,5))
        if fit:
            cam=pose(model,(fit['scale'],fit['origin'],fit['n'],fit['mean']))
            if cam is not None:
                out=feet(rows,t,cam,kit)
                hits,all_hits=alignment(q,out)
                if hits>=4 and hits>=.75*all_hits:
                    cams[t]=cam
                else:out=np.empty((0,5))
        if n>=4 and n>=.75*total:
            if len(out):hud=hud[cdist(hud[:,:2],out[:,:2]).min(1)>1.5]
            out=np.vstack([out,hud])
        hits,total=alignment(q,out)
        if hits>=5 and hits>=.78*total:
            dots[t]=out
            regs[t]=[int(hits),int(total)]
    return dots,cams,regs,dict(calibrated=len(cams),registered=len(dots),requested=len(times),
                              lens=model,kit=kit.tolist())


def paired_hits(t,rows,other,main,alt):
    """Match ball peaks under two independently fitted views. No height credit."""
    if t not in main or t not in alt:return []
    votes=[]
    for i in range(5*t,5*t+5):
        def candidates(seq,cam):
            ret=[]
            for x,y,q in seq[i][1]:
                if not (q>=.38 and 12<x<948 and 58<y<507):continue
                if 380<x<580 and y>410:continue
                if 710<x and y<120:continue
                p=cam.ground([x,y])
                if np.any(p<[-1,-1]) or np.any(p>[106,69]):continue
                if min(np.linalg.norm(p-[s,34]) for s in (11,52.5,94))<2.6:continue
                if min(np.linalg.norm(p-[s,w]) for s in (0,105) for w in (30.34,37.66))<1.6:continue
                ret.append((p,q))
            return ret
        a,b=candidates(rows,main[t]),candidates(other,alt[t])
        if not a or not b:continue
        cost=cdist([p for p,_ in a],[p for p,_ in b])
        for j,k in pairs(cost,1.75):
            p,qa=a[j];r,qb=b[k]
            score=(qa*qb)**.5-.12*cost[j,k]
            if score<.46:continue
            votes.append((i,.6*p+.4*r,score,p,r))
    if not votes:return []
    out=[]
    for _,p,_,_,_ in sorted(votes,key=lambda v:-v[2]):
        if any(np.linalg.norm(p-q[0])<1.6 for q in out):continue
        group={}
        for v in votes:
            if np.linalg.norm(v[1]-p)<1.25 and (v[0] not in group or group[v[0]][2]<v[2]):group[v[0]]=v
        if len(group)<2:continue
        score=np.mean([v[2] for v in group.values()])
        if score<.55:continue
        pos=np.median([v[1] for v in group.values()],axis=0)
        evidence=[[i,*v[3].round(3).tolist(),*v[4].round(3).tolist(),round(float(v[2]),4)] for i,v in group.items()]
        out.append((pos,float(score),evidence))
    return out


def best_chain(hits):
    """Dynamic programming over candidate clusters with a short occlusion edge."""
    states=[]
    for i in sorted(hits):
        for p,q,evidence in hits[i]:
            reward=q+.13*len(evidence)
            best=reward;chain=[]
            for score,history in states:
                t,r,*_=history[-1]
                if not 1<=i-t<=6:continue
                velocity=(p-r)/(i-t)
                if np.linalg.norm(velocity)>3.5:continue
                penalty=.12*np.linalg.norm(velocity)+.13*(i-t-1)
                if len(history)>1:
                    u,s,*_=history[-2]
                    penalty+=.09*np.linalg.norm(velocity-(r-s)/(t-u))
                if score+reward-penalty>best:
                    best=score+reward-penalty;chain=history
            states.append((best,chain+[(i,p,q,evidence)]))
    if not states:return []
    chain=max(states,key=lambda r:r[0])[1]
    if len(chain)<4 or sum(q>.67 for t,p,q,h in chain)<3:return []
    if np.linalg.norm(np.ptp([p for _,p,_,_ in chain],axis=0))<2:return []
    return chain


def paired_ball(fs,rows,other,main,alt,stats):
    from .continuous_replay import shots
    from .replay_motion import distance
    for lo,hi in shots(fs,True):
        i=lo
        while i<hi:
            if fs[i]['ball'][2]!=7 or fs[i].get('goal_region'):
                i+=1
                continue
            start=i
            while i<hi and fs[i]['ball'][2]==7:i+=1
            if i-start<4:continue
            end=i
            # Camera-only forecasts immediately following a gap can inherit
            # a false peak. Give the paired path a chance to disprove it.
            while end<min(hi,i+9) and fs[end]['ball'][2] in (2,4,6):
                f=fs[end]
                if f.get('reconstruction',{}).get('22') or f.get('flight3d') or f.get('restart'):break
                end+=1
            hits={t:paired_hits(t,rows,other,main,alt) for t in range(start,end)}
            path=best_chain(hits)
            # Keep the last reading before a fast departure only when the
            # unchanged next sample is still physically reachable.
            while path and path[-1][0]>=i and path[-1][0]+1<hi:
                v,p,_,_=path[-1]
                if distance(p/METRES+ORIGIN,fs[v+1]['ball'])<=7.35:break
                path.pop()
            if len(path)<4 or path[0][0]>start+1 or sum(t<i for t,*_ in path)<3:continue
            if path[0][0]==start+1 and start!=lo:continue
            # Only replace an existing camera run if both feeds repeatedly
            # disagree with it and the new route reconnects at the far side.
            b=path[-1][0]
            if b>=i:
                disputed=[t for t,p,q,h in path if t>=i and q>.65 and
                          np.linalg.norm((np.array(fs[t]['ball'][:2])-ORIGIN)*METRES-p)>4]
                if len(disputed)<3:continue
                if any(fs[t]['ball'][2]==4 and t not in disputed for t in range(i,b+1)):continue
            if any(f.get('goal_region') or f.get('air_projection') or f.get('cross_flight')
                   or f.get('flight3d') or f.get('kick_view') for f in fs[start:b+1]):continue
            if any(f['live'] and not start<=t<=b and any(start<=v<=b for v in f.get('supports',{}).get('ball',[]))
                   for t,f in enumerate(fs)):continue
            # Paired camera ground intersections are unsafe for unsupported
            # lofted balls. Require repeated proximity to observed players.
            contacts=0
            for t,p,q,h in path:
                if any(v[3] in (1,3,4) and np.linalg.norm((np.asarray(v[1:3])-ORIGIN)*METRES-p)<2.4
                       for key in ('team','other') for v in fs[t][key]):contacts+=1
            if contacts<max(3,len(path)*.45):continue
            ticks=[v[0] for v in path]
            xy=np.array([v[1] for v in path])
            route=np.column_stack([np.interp(np.arange(start,b+1),ticks,c) for c in xy.T])
            extra=[]
            if ticks[0]>start:
                if start not in main:continue
                for v in range(start*5,start*5+5):
                    for x,y,q in rows[v][1]:
                        if q<.85:continue
                        g=main[start].ground([x,y])
                        if np.linalg.norm(g-xy[0])<2.8:
                            extra.append([v,*g.round(4).tolist(),q]);break
                if len(extra)<2:continue
                route[0]=np.median(np.asarray(extra)[:,1:3],axis=0)
            positions=(route/METRES+ORIGIN).round(3).tolist()
            if start>lo and distance(positions[0],fs[start-1]['ball'])>7.35:continue
            if b+1<hi and distance(positions[-1],fs[b+1]['ball'])>7.35:continue
            if any(not (11.5<=x<=210.5 and 9<=y<=119) for x,y in positions):continue
            evidence=[[t,*p.round(4).tolist(),round(q,4),h] for t,p,q,h in path]
            for t,position in enumerate(positions,start):
                f=fs[t]
                meta=dict(method='paired_ball',anchors=[[v,22] for v in ticks],previous=f['ball'][:3],
                          evidence=evidence,extra=extra,contacts=contacts)
                f.setdefault('reconstruction',{})['22']=meta
                f.setdefault('supports',{})['ball']=ticks
                f['ball']=[*position,6]
                f['paired_ground']=True
                stats['paired_ball']+=1


def recover(fs,rows,other,main,shift,stats):
    from .state_hud import follow
    dots,cams,regs,summary=observe(fs,other,shift)
    weak=[t for t in dots if any(point(fs[t],j)[2]==7 for j in range(22))]
    follow(fs,dots,weak,stats,alternate=regs)
    paired_ball(fs,rows,other,main,cams,stats)
    return summary
