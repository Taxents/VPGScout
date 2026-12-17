"""Anonymous review of coloured triangles against red discs on a single feed."""
from collections import Counter,defaultdict
import numpy as np
from scipy.spatial.distance import cdist
from .replay_motion import distance,between,stable_flanks,curve
from .bridge_competition import wins
from .weak_paths import colours,conflict,join,weak_points,contradicted


def select(row):
    # The opponent class must have red contrast against its local background.
    p=row.astype(np.int16)
    discs=p[(p[:,3]>=155)&(p[:,12]-p[:,11]>=18)&(p[:,12]-p[:,10]>=13)]
    own=p[p[:,2]>=145]
    if not 6<=len(discs)<=13 or len(own)>18:return [[],[]]
    return [[(int(r[0]),int(r[1]),int(r[c])) for r in group] for c,group in ((2,own),(3,discs))]


def chains(rows):
    # Only unique mutual nearest neighbours. Break at ambiguity, including coincident dots.
    paths=[]
    prev=[]
    for i,points in enumerate(rows):
        if not points:
            prev=[]
            continue
        new=[]
        if prev:
            a=np.array([p[i-1][:2] for p in prev])
            b=np.array([p[:2] for p in points])
            d=cdist(a,b)
            best=d.argmin(axis=0)
        for j,p in enumerate(points):
            path=None
            if prev:
                k=best[j]
                v=d[k,j]
                if v<=4.2 and (d[k,:]<v+1.1).sum()==1 and (d[:,j]<v+1.1).sum()==1:
                    path=prev[k]
            if path is None:
                path={}
                paths.append(path)
            path[i]=p
            new.append(path)
        prev=new
    return [p for p in paths if len(p)>=3 and sum(q>=200 for _,_,q in p.values())>=2]


def bridge(rows,paths,cuts,labels=None,peaks=None):
    starts=defaultdict(list)
    ends=defaultdict(list)
    seen=defaultdict(list)
    links={}
    gaps={}
    for k,path in enumerate(paths):
        starts[min(path)].append(k)
        ends[max(path)].append(k)
        for i in path:seen[i].append(path)
    for gap in (1,2,3,4,5,6):
        for i,keys in ends.items():
            j=i+gap+1
            if j not in starts or any(t in cuts for t in range(i+1,j+1)):continue
            for key in keys:
                if key in links:continue
                a=paths[key]
                for dest in starts[j]:
                    b=paths[dest]
                    if dest in gaps or distance(a[i],b[j])>1.1+2*(j-i):continue
                    if any(sum(distance(path[t],p)<3 for p in rows[t])!=1 for path,t in ((a,i),(b,j))):continue
                    if conflict(labels,a,b,i,j):continue
                    track={t:(a if t<=i else b)[t][:2] for t in (i-2,i-1,i,j,j+1,j+2)}
                    if not stable_flanks(track,i,j,6) or not wins(a,b,i,j,seen[i],seen[j]):continue
                    proposal={}
                    for t in range(i+1,j):
                        pos=between(track[i],track[j],(t-i)/(j-i))
                        if distance(pos,curve(track,i,j,t))>.8:break
                        if len(rows[t])>=11 or any(distance(p,pos)<1.9 for p in rows[t]):break
                        proposal[t]=(*pos,0)
                    if len(proposal)!=gap or contradicted(peaks,proposal):continue
                    for t,p in proposal.items():rows[t].append(p)
                    links[key]=dest
                    gaps[dest]=proposal
                    break
    return links,gaps


def temporal_selection(records,live,cuts):
    """Keep faint red peaks only with distinct, bidirectional motion support."""
    cuts=set(cuts)
    candidates=[]
    for row,ok in zip(records,live,strict=True):
        p=row.astype(np.int16)
        red=p[(p[:,3]>=155)&(p[:,12]-p[:,11]>=4)&(p[:,12]-p[:,10]>=2)]
        candidates.append(red if ok and 5<=len(red)<=13 else p[:0])
    for i,(row,ok) in enumerate(zip(records,live,strict=True)):
        base=select(row) if ok else [[],[]]
        if (not ok or i==0 or i+1==len(live) or i in cuts or i+1 in cuts or
                any(not len(candidates[t]) for t in (i-1,i,i+1))):
            yield base
            continue
        left,mid,right=candidates[i-1:i+2]
        prev=cdist(mid[:,:2],left[:,:2])
        post=cdist(mid[:,:2],right[:,:2])
        red=[]
        for j,r in enumerate(mid):
            strong=r[12]-r[11]>=18 and r[12]-r[10]>=13
            if not strong:
                if r[3]<205:
                    continue
                a,b=prev[j].argmin(),post[j].argmin()
                if any(cost>3 or np.sum(matrix[j]<cost+1)!=1 or np.sum(matrix[:,k]<cost+1)!=1
                       for matrix,k,cost in ((prev,a,prev[j,a]),(post,b,post[j,b]))):
                    continue
                if np.linalg.norm(left[a,:2]+right[b,:2]-2*r[:2])>2.5:
                    continue
                if min(left[a,3],right[b,3])<185:
                    continue
            red.append((int(r[0]),int(r[1]),int(r[3])))
        own=[(int(r[0]),int(r[1]),int(r[2])) for r in row if r[2]>=145]
        yield [own,red] if 6<=len(red)<=11 and len(own)<=18 and len(red)>len(base[1]) else base


def build(records,live,cuts,*,weak=None,refine=True,extra=None,crowded=None,temporal=False,selection=None):
    if len(records)!=len(live):raise ValueError('Different live timeline')
    if selection is None:
        selected=(list(temporal_selection(records,live,cuts)) if temporal else
                  [select(r) if ok else [[],[]] for r,ok in zip(records,live)])
    else:
        selected=list(selection(records,live,cuts))
        if len(selected)!=len(records) or any(
                len(row)!=2 or any(len(side)>11 or (not ok and side) for side in row)
                for row,ok in zip(selected,live)):
            raise ValueError('Invalid auxiliary radar selection')
    if sum(len(a)>=5 and len(b)>=8 for a,b in selected)<max(30,.35*sum(live)):return
    cuts_for_display=set(cuts)
    cuts=cuts_for_display|{i for i,v in enumerate(live) if not v}
    frames=[[[],[]] for _ in live]
    stats=[]
    for side in (0,1):
        rows=[s[side] for s in selected]
        paths=[]
        edges=sorted({0,len(rows)}|cuts)
        for lo,hi in zip(edges,edges[1:]):
            paths.extend({i+lo:p for i,p in path.items()} for path in chains(rows[lo:hi]))
        # If more than eleven strong paths survive at once, withhold that side at that instant.
        accepted=Counter(i for path in paths for i in path)
        clean=[]
        for path in paths:
            segment={}
            for i,p in path.items():
                if accepted[i]>11:
                    if len(segment)>=3:clean.append(segment)
                    segment={}
                else:segment[i]=p
            if len(segment)>=3:clean.append(segment)
        paths=clean
        occupied=[[] for _ in rows]
        for path in paths:
            for i,p in path.items():occupied[i].append(p)
        labels=colours(records) if refine and side==0 else None
        peaks=weak_points(records,side) if refine else None
        links,gaps=bridge(occupied,paths,cuts,labels,peaks)
        added=join(peaks,occupied,paths,cuts,links,gaps,labels) if refine else []
        if side==0 and refine and extra is not None:
            from .weak_paths import corroborate
            # Only unclaimed endpoints are eligible after the primary pass.
            combined=corroborate(peaks,extra)
            added.extend(join(combined,occupied,paths,cuts,links,gaps,labels))
        if weak is not None:weak.append(added)
        if labels and crowded is not None:
            from .crowded_paths import recover
            crowded.extend(recover(occupied,paths,cuts,links,gaps,labels))
        for k,path in enumerate(paths):
            if k in gaps:continue
            key=k
            while True:
                for i,(x,y,q) in paths[key].items():frames[i][side].append([x,y,k,q])
                if key not in links:break
                key=links[key]
                for i,(x,y,q) in gaps[key].items():frames[i][side].append([x,y,k,q])
        stats.append(dict(observed=sum(map(len,paths)),fragments=len(paths),links=len(links),
                          interpolated=sum(map(len,gaps.values())),peak_links=len(added),overfull=sum(n>11 for n in accepted.values())))
    # Gold observations stay separate from camera contacts and require
    # a unique peak with a neighbouring observation in the same live shot.
    gold=[]
    for row,(a,b) in zip(records,frames):
        points=[(int(p[0]),int(p[1])) for p in row if p[4]>=218]
        gold.append(points[0] if len(points)==1 and sum(bool(p[3]) for p in a+b)>=10 else None)
    ball=[p if p and any(0<=j<len(gold) and max(i,j) not in cuts and gold[j] and
        distance(p,gold[j])<=7.5 for j in (i-1,i+1)) else None for i,p in enumerate(gold)]
    if extra is not None:
        from .fade_extension import extend
        stats[0]['extended']=extend(records,extra,frames,cuts)
    totals=[len(a)+len(b) for (a,b),ok in zip(frames,live) if ok]
    result=dict(frames=frames,ball=ball,stats=stats,live=len(totals),complete=totals.count(22),
                median=float(np.median(totals)),both_eight=sum(min(len(a),len(b))>=8 for a,b in frames),
                analysis_eligible=False)
    if refine:
        from .radar_visibility import visible
        excluded=visible(records,live,cuts_for_display)
        if excluded:result['unclassified']=excluded
        from .contrast_paths import recover
        contrast=recover(records,frames,live,cuts)
        if contrast:result['contrast']=contrast
        from .pair_crossing import resolve
        crossings=resolve(records,frames,cuts)
        if crossings:result['crossings']=crossings
    return result


def scan(store,live,cuts,progress=None,*,record=None):
    """Reuse the indexed queue frames, probing three small windows before a full decode."""
    import torch
    from pathlib import Path
    from .temporal_radar import TemporalRadar
    from .pair_shapes import infer
    from .classic_radar import crop
    if len(store)!=len(live) or len(store)<180 or not torch.cuda.is_available():return
    if torch.cuda.mem_get_info()[0]<512*1024**2:return
    path=Path(__file__).with_name('models')/'pair-triangles-v1.pt'
    model=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
    model.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
    n=len(live)
    def heartbeat():
        if progress:progress()
    def block(lo,hi):
        heartbeat()
        inputs=[crop(store[k]) for k in range(max(0,lo-1),min(n,hi+1))]
        result=infer(model,inputs,heartbeat)
        first=int(lo>0)
        return result[first:first+hi-lo]
    votes=0
    good=np.flatnonzero(live)
    if len(good)<180:return
    for fraction in (.18,.44,.74):
        i=min(n-36,int(good[int(len(good)*fraction)]))
        rows=block(i,i+36)
        support=sum(len(a)>=5 and len(b)>=8 for a,b in map(select,rows))
        votes+=int(support>=15)
    if votes<2:return
    rows=[]
    for current in range(0,n,96):
        rows.extend(block(current,min(current+96,n)))
    if record is not None:record.extend(rows)
    heartbeat()
    return build(rows,live,cuts)


def red_votes(rows):
    """Count clear red opponent formations, regardless of archive or fixture."""
    total=0
    for row in rows:
        pts=row.tolist()
        red=sum(p[3]>=225 and p[12]-p[11]>=18 and p[12]-p[10]>=13 for p in pts)
        if 8<=red<=11 and 6<=sum(p[2]>=215 for p in pts)<=12:total+=1
    return total


class Capture:
    """Bounded raw crop batches with one adjacent sample on each side."""
    def __init__(self,*,extensions=False,detect_layout=False):
        self.probing=detect_layout
        self.alternate=None
        self.discs=[]
        self.votes=[0,0]
        self.layout='triangles'
        self.layout_error=None
        self.extensions=extensions
        self.aux=None
        self.extra=[]
        self.aux_error=None
        self.model=None
        self.rows=[]
        self.batch=[]
        self.enabled=True
        self.error=None

    def stop(self):
        self.enabled=False
        self.alternate=None
        self.discs.clear()
        self.aux=None
        self.extra.clear()
        self.model=None
        self.batch.clear()
        self.rows.clear()

    def append(self,img):
        if not self.enabled:return
        if not self.batch:self.batch.append(img.copy())
        self.batch.append(img.copy())
        if len(self.batch)>=98:self.flush()

    def extend_batch(self,rows,final=False):
        from .seven_radar import Window
        if self.aux is None:self.aux=Window()
        visible=[len(select(r)[1])>=6 for r in rows]
        self.extra.extend(self.aux.push(self.batch[1:-1],visible,final))

    def probe_layout(self,rows):
        from pathlib import Path
        import torch
        from .pair_shapes import infer
        from .temporal_radar import TemporalRadar
        self.votes[0]+=red_votes(rows)
        if self.votes[0]>=32:
            self.probing=False
            return
        if self.alternate is None:
            if torch.cuda.mem_get_info()[0]<512*1024**2:raise RuntimeError('Low GPU memory')
            path=Path(__file__).with_name('models')/'red-triangles-v1.pt'
            self.alternate=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
            self.alternate.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
        candidate=infer(self.alternate,self.batch,lambda:None)[1:-1]
        if len(candidate)!=len(rows):raise ValueError('Different layout timeline')
        self.discs.extend(candidate)
        self.votes[1]+=red_votes(candidate)
        if len(self.rows)>=192 and self.votes[1]>=max(55,5*self.votes[0]):
            self.layout='discs'
            self.model=self.alternate
            self.rows=self.discs
            self.discs=[]
            self.probing=False
            self.extensions=False
            self.aux=None
            self.extra.clear()
        if len(self.rows)>=960:self.probing=False

    def flush(self,final=False):
        from pathlib import Path
        import torch
        from .pair_shapes import infer
        try:
            if self.model is None:
                if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<512*1024**2:
                    self.stop()
                    return
                from .temporal_radar import TemporalRadar
                path=Path(__file__).with_name('models')/'pair-triangles-v1.pt'
                self.model=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
                self.model.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
            rows=infer(self.model,self.batch,lambda:None)[1:-1]
            self.rows.extend(rows)
            if self.probing:
                try:self.probe_layout(rows)
                except InterruptedError:raise
                except Exception as exc:
                    self.layout_error=type(exc).__name__
                    self.probing=False
                if not self.probing:
                    self.alternate=None
                    self.discs.clear()
            if self.extensions:
                try:self.extend_batch(rows,final)
                except InterruptedError:raise
                except Exception as exc:
                    self.aux_error=type(exc).__name__
                    self.extensions=False
                    self.aux=None
                    self.extra.clear()
            del self.batch[:-2]
            # Do not keep running on the wrong HUD for the entire match.
            if len(self.rows)==960 and sum(len(a)>=5 and len(b)>=8 for a,b in map(select,self.rows))<60:
                self.stop()
        except InterruptedError:raise
        except (RuntimeError,ValueError,OSError) as exc:
            self.error=type(exc).__name__
            self.stop()

    def finish(self,n):
        if self.enabled and len(self.batch)>1:
            self.batch.append(self.batch[-1])
            self.flush(final=True)
        self.batch.clear()
        self.model=None
        self.aux=None
        self.alternate=None
        self.discs.clear()
        if len(self.rows)==n:return self.rows

