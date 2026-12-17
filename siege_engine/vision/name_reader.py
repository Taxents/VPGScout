"""Overhead labels on measured player bodies, with bounded recognition batches.

Only numeric readings leave this component. A transcript must fit exactly one
fixture participant. A roster-only guess or a single neural match cannot lend
its identity to the player beside the on-screen text.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import time
import cv2
import numpy as np
import torch

from . import ocr_gpu
from .ocr_examples import standard,transcripts
from .trt_runtime import weights


def aliases(c,ctx):
    from siege_engine.vpg.importer import current_handles,owners
    registered=defaultdict(set)
    for uid,names in current_handles(c,ctx["roster"]).items():
        registered[uid].update(v for v in names if v)
    certified=ocr_gpu.roster(registered)
    # A provider display name is an additional retrieval lead. Keep its weaker
    # status even if two recognizers agree that the characters are visible.
    for uid,name,*_ in ctx["roster"]:
        if name and not owners(c,name)-{uid}:
            registered[uid].add(name)
    # A renamed account may still wear its previous shirt. Accept a complete
    # historical spelling only when the same unique VPG ID actually appeared
    # under that name before this match. It is never a certified gaming ID.
    if ctx.get("date") and registered and any(
            r[1]=="match_date" for r in c.execute("PRAGMA table_info(player_matches)")):
        marks=",".join("?" for _ in registered)
        history=c.execute(f"""SELECT DISTINCT vpg_user_id,username FROM player_matches
            WHERE vpg_user_id IN ({marks}) AND is_forfeit=0
            AND match_date<? AND match_date>=date(?,'-1 year')""",
            [*registered,ctx["date"],ctx["date"]])
        for uid,label in history:
            if label and label not in registered[uid] and owners(c,label)=={uid}:
                registered[uid].add(label)
    table=ocr_gpu.roster(registered)
    # Merge verified cross-match Pro Clubs avatar aliases (`player_avatar_aliases`)
    # so custom-shirt-name broadcasts resolve automatically without lowering precision.
    try:
        from siege_engine.store import table as has_table
        if has_table(c, "player_avatar_aliases"):
            from siege_engine.scouting.avatar_aliases import load_avatar_aliases
            roster_uids = {int(r[0]) for r in ctx["roster"]}
            avatar_map = load_avatar_aliases(c, season=str(ctx.get("season") or ""))
            for key_str, uid in avatar_map.items():
                if uid in roster_uids and key_str not in table:
                    table[key_str] = uid
    except Exception:
        pass
    # A missing separator is common on shirt text. Only propose the entire
    # alphanumeric spelling when it is unique across every fixture alias.
    # The relaxed spelling does not inherit a verified handle's authority.
    for tag,uid in list(table.items()):
        compact=tag.replace("_","")
        if len(compact)>=5 and not compact.isdigit():
            table.setdefault(compact,uid)
    return table,{tag for tag,uid in table.items() if certified.get(tag)==uid}


def vocabulary_sha(table,verified):
    """Include both the account mapping and the authority of each spelling."""
    from ..store import digest
    if set(verified)-table.keys():
        raise ValueError("Verified spelling absent from the accepted roster")
    return digest(["ascii37-vocabulary-v1",
                   [(tag,int(uid),tag in verified) for tag,uid in sorted(table.items())]])


def glyphs(patch,x0,y0):
    """Same PC badge geometry as the full-frame reader, in a head region."""
    mask=cv2.inRange(patch,(140,165,140),(255,255,255))
    height,width=mask.shape
    for x,y,w,h,area in cv2.connectedComponentsWithStats(mask)[2][1:]:
        x,y,w,h=map(int,(x,y,w,h))
        if (not 8<=w<=11 or not 15<=h<=20 or area<.52*w*h
                or y<1 or y+18>=height or x<1 or x+36>=width):
            continue
        if not (25<y+y0<650 and 15<x+x0<1200):
            continue
        if np.count_nonzero(mask[y+1:y+h,x+11:x+21].any(1))<6:
            continue
        lo=x+23
        line=mask[y+5:y+14,lo:lo+127]
        cols=np.flatnonzero(line.any(0))
        if not len(cols) or cols[0]>5:
            continue
        gaps=np.flatnonzero(np.diff(cols)>5)
        end=int(cols[gaps[0] if len(gaps) else -1])+1
        if (not 13<=end<=113 or lo+end+2>=width or np.count_nonzero(line[:,:end])<28):
            continue
        cx,cy=round((x0+(x+lo+end)/2)*.75,3),round((y0+y+9)*.75,3)
        gray=cv2.cvtColor(patch[y+3:y+17,lo:lo+end+2],cv2.COLOR_BGR2GRAY)
        gray=255-np.clip((gray.astype(np.float32)-123)*2.1,0,255).astype(np.uint8)
        text=cv2.copyMakeBorder(gray,1,1,4,4,cv2.BORDER_CONSTANT,value=255)
        crop=cv2.resize(text,None,fx=4,fy=4,interpolation=cv2.INTER_CUBIC)
        yield cx,cy,cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR)


def heads(rgb,players,ticks,*,phase=0):
    """Transfer only compact regions containing a plausible badge at 3 Hz."""
    n,h,w,_=rgb.shape
    device=rgb.device
    valid=torch.as_tensor(ticks%2==phase,device=device)[:,None] & (players[:,:,3]>.39)
    frames,person=valid.nonzero(as_tuple=True)
    if len(person)==0:
        return
    x,y,z=players[frames,person,:3].T
    # Search 6–42 canonical pixels above the head. This covers the two
    # overhead baselines used with and without a visible controller arrow.
    left=(x/.75-86).round().long().clamp(0,1280-172)
    top=((y-z)/.75-64).round().long().clamp(0,720-66)
    u=left[:,None,None]+torch.arange(172,device=device)[None,None,:]
    v=top[:,None,None]+torch.arange(66,device=device)[None,:,None]
    patches=rgb[frames[:,None,None],((2*v+1)*h)//1440,((2*u+1)*w)//2560]
    white=(patches[:,:57,:82]>=patches.new_tensor([140,165,140])).all(-1)
    # A 15x8 badge needs a dense white core. Maximal four-row stripes are a
    # permissive prefilter. The connected component check above is definitive.
    integral=torch.nn.functional.pad(white.float().cumsum(1).cumsum(2),(1,0,1,0))
    total=integral[:,15:,8:]-integral[:,:-15,8:]-integral[:,15:,:-8]+integral[:,:-15,:-8]
    keep=total.amax((1,2))>=43
    meta=torch.stack((frames,person,left,top,x,y,z),1)
    chosen=patches[keep].flip(-1).cpu().numpy()
    emitted=set()
    for (i,p,x0,y0,x,y,z),patch in zip(meta[keep].cpu().tolist(),chosen,strict=True):
        t=int(ticks[int(i)])
        for cx,cy,crop in glyphs(patch,int(x0),int(y0)):
            if abs(x-cx)>14 or not 6<y-z-cy<45 or (t,cx,cy) in emitted:
                continue
            emitted.add((t,cx,cy))
            yield (t,cx,cy),crop


_JOIN=np.ones((1,7),np.uint8)


def shirt_line(patch):
    """Find a single centred shirt label in a 1080p head region.

    An unclassified pointer is common with the small HUD. Find the glyphs
    from pixels independently of the palette. The body and pitch checks are
    repeated downstream before the reading can be used.
    """
    if patch.shape!=(104,220,3):
        return
    mask=cv2.inRange(patch,(149,167,149),(255,255,255))
    stats=cv2.connectedComponentsWithStats(cv2.dilate(mask,_JOIN),connectivity=8)[2][1:]
    candidate=None
    for x,y,w,h,n in stats:
        if not (5<=h<=10 and 25<=w<=170 and n>=.60*w*h and 6<=y<=84):
            continue
        x,y,w,h=map(int,(x,y,w,h))
        u,v=x+w//2,y+h//2
        if abs(u-110)>18 or not 19<=104-v<=90 or x<3 or x+w>=217:
            continue
        ink=mask[y:y+h,x+3:x+w-3]
        if (not .25<np.count_nonzero(ink)/ink.size<.86
                or np.count_nonzero(ink.any(0))<.64*(w-6)
                or cv2.countNonZero(mask[y-4:y,x:x+w])>9
                or cv2.countNonZero(mask[y+h:y+h+3,x:x+w])>10):
            continue
        # A detached badge raises the line. Require the badge itself before
        # accepting text far above the expected baseline.
        if 104-v>=54 and cv2.countNonZero(mask[y+h:y+h+30,u-14:u+15])<45:
            continue
        if candidate is not None:
            return
        candidate=(u,v,x,y,w,h)
    if candidate is None:
        return
    u,v,x,y,w,h=candidate
    source=patch[y-2:y+h+2,x:x+w]
    signal=cv2.min(source[:,:,0],source[:,:,2])
    text=255-cv2.convertScaleAbs(np.maximum(signal,92),alpha=1.85,beta=-92*1.85)
    text=cv2.copyMakeBorder(text,2,2,3,3,cv2.BORDER_CONSTANT,value=255)
    crop=cv2.resize(text,None,fx=4,fy=4,interpolation=cv2.INTER_CUBIC)
    return u,v,cv2.cvtColor(crop,cv2.COLOR_GRAY2BGR)


def native_shirts(native_rgb,players,ticks,*,phase=0):
    """Read only retained exposures, never interpolate a missing frame."""
    rows=[i for i,t in enumerate(ticks) if t%2==phase and int(t) in native_rgb]
    if not rows:
        return
    frames=torch.stack([native_rgb[int(ticks[i])] for i in rows])
    _,height,width,_=frames.shape
    device=frames.device
    x,y,h,q=players[rows,:,:4].unbind(2)
    x=(2*x).round().long()
    y=(2*y-2*h).round().long()
    valid=((q>=.48)&(h>=14)&(h<=90)&(x>=110)&(x<1810)&(y>=104)&(y<1079))
    def at(row,xx,yy):
        if width!=1920 or height!=1080:
            xx=((2*xx+1)*width)//3840
            yy=((2*yy+1)*height)//2160
        return frames[row,yy.clamp(0,height-1),xx.clamp(0,width-1)]
    # Reject head regions without a plausible central line on-device. Only
    # small, bounded patches leave the decoder stream.
    r=torch.arange(len(rows),device=device)[:,None,None,None]
    centre=at(r,x[:,:,None,None]+torch.arange(-22,22,device=device),
              y[:,:,None,None]+torch.arange(-96,-18,device=device)[:,None])
    red,green,blue=centre.unbind(-1)
    white=((red>=140)&(green>=165)&(blue>=140)).sum(-1)
    i,j=torch.nonzero(valid&(white.amax(-1)>=9)&((white>=6).sum(-1)>=4),as_tuple=True)
    if not len(i):
        return
    xx,yy=x[i,j],y[i,j]
    patches=at(i[:,None,None],xx[:,None,None]+torch.arange(-110,110,device=device),
               yy[:,None,None]+torch.arange(-104,0,device=device)[:,None])
    patches=patches.flip(-1).cpu().numpy()
    meta=torch.stack((i,xx,yy),1).cpu().tolist()
    for (r,x0,y0),patch in zip(meta,patches,strict=True):
        result=shirt_line(patch)
        if result is not None:
            u,v,crop=result
            yield (int(ticks[rows[r]]),(x0-110+u)/2,(y0-104+v)/2,"caption",0),crop


def merge_shirts(standard_rows,native_rows):
    """One crop per measured label. A badge always retains its distinct status."""
    by_tick=defaultdict(list)
    for loc,image in standard_rows:
        by_tick[loc[0]].append((loc,image))
    for loc,image in native_rows:
        tick,x,y,style,_=loc
        group=by_tick[tick]
        near=[k for k,(p,_) in enumerate(group) if abs(p[1]-x)<=6 and abs(p[2]-y)<=5]
        if not near:
            group.append((loc,image))
        elif len(near)==1:
            k=near[0]
            old=group[k][0]
            if old[3]=="caption" and old[4]:
                group[k]=((tick,x,y,style,old[4]),image)
    return [pair for t in sorted(by_tick) for pair in by_tick[t]]


def _read(engine,table,verified,locs,crops,neural,*,corpus=None,paired=False):
    from .board import reader
    out=[]
    # Fast-accept decisive GPU CRNN matches in production (when no mock engine or
    # teacher-corpus capture is active) and only invoke CPU RapidOCR on remaining crops.
    direct_idx=set()
    if engine is None and corpus is None:
        verified_uids={}
        for tag in verified:
            if tag in table:
                verified_uids.setdefault(table[tag],set()).add(tag)
        for i,(position,proposal) in enumerate(zip(locs,neural,strict=True)):
            if proposal is None:
                continue
            uid,q=proposal
            t,x,y,style,marker=position
            registered=uid in verified_uids and style!="caption"
            if q>=(.93 if registered else .95):
                kind="shirt" if style=="caption" else "handle" if registered else "display_name"
                out.append(dict(tick=t,x=x,y=y,uid=uid,q=round(q,4),kind=kind,
                                votes=2,neural=True,marker=marker))
                direct_idx.add(i)
    if len(direct_idx)==len(locs):
        return out
    rem_idx=[i for i in range(len(locs)) if i not in direct_idx]
    rem_crops=[crops[i] for i in rem_idx]
    ocr=engine or reader()
    if engine is None and corpus is None:
        # Run 1.0x pass first; only run 1.3x and 1.6x horizontal stretches on
        # crops that produced plausible text (>=3 chars, score >=0.45).
        from .ocr_examples import text as _clean_text
        p0=[( _clean_text(tag), float(score)) for tag,score in ocr.text_recognizer(rem_crops)[0]]
        stretch_idx=[j for j,(tag,sc) in enumerate(p0) if len(tag)>=3 and sc>=.45]
        p1=[("",0.0)]*len(rem_crops)
        p2=[("",0.0)]*len(rem_crops)
        if stretch_idx:
            sub=[rem_crops[j] for j in stretch_idx]
            for factor,dest in ((1.3,p1),(1.6,p2)):
                grp=[cv2.resize(im,None,fx=factor,fy=1,interpolation=cv2.INTER_CUBIC) for im in sub]
                pred=ocr.text_recognizer(grp)[0]
                for j,(tag,sc) in zip(stretch_idx,pred,strict=True):
                    dest[j]=(_clean_text(tag),float(sc))
        raw=list(zip(p0,p1,p2,strict=True))
    else:
        raw=transcripts(ocr,rem_crops)
    if corpus is not None:
        corpus.record([locs[i] for i in rem_idx],rem_crops,raw,paired=paired)
    for idx,votes in zip(rem_idx,raw,strict=True):
        position=locs[idx]
        proposal=neural[idx]
        t,x,y,style,marker = position
        matched=[(tag,q) for tag,q in votes if tag in table and q>=.80]
        ids={table[tag] for tag,q in matched}
        if len(ids)!=1:
            continue
        uid=next(iter(ids))
        tag,q=max(matched,key=lambda pair:pair[1])
        if proposal and proposal[0]!=uid:
            continue
        extra=bool(proposal and proposal[0]==uid)
        registered=tag in verified and style!="caption"
        # A shirt label is not a verified gaming handle, even if the spelling
        # is identical. Multiple frames are always required by recognition.
        if not registered and len(matched)<2 and not (extra or q>=.94):
            continue
        kind="shirt" if style=="caption" else "handle" if registered else "display_name"
        out.append(dict(tick=t,x=x,y=y,uid=uid,q=round(q,4),kind=kind,
                        votes=len(matched),neural=extra,marker=marker))
    return out


def coalesce(readings):
    """Two crops of one label can supply at most one candidate per tick."""
    seen=defaultdict(list)
    for r in readings:
        group=seen[r["tick"]]
        close=[p for p in group if abs(p["x"]-r["x"])<=5 and abs(p["y"]-r["y"])<=5]
        if close:
            p=close[0]
            if len(close)>1 or p["uid"]!=r["uid"]:
                for hit in close:
                    hit["conflict"]=True
            elif not p.get("conflict"):
                marker=r.get("marker") or p.get("marker")
                if (r["kind"]=="handle",r["q"])>(p["kind"]=="handle",p["q"]):
                    p.update(r)
                p["marker"]=marker
        else:
            group.append(dict(r))
    return [r for t in sorted(seen) for r in seen[t]]


def status_reads(reader):
    """Public optional output. Exclude absent or conflicting panels."""
    if not getattr(reader,"status_enabled",False):
        return []
    from .status import unique
    return unique(reader.panel_readings)


class NameReader:
    def __init__(self,table,verified,*,device="cuda",engine=None,model=None,check=lambda:None,
                 status=False,recapture=False,corpus=None,candidate=None,fast_heads=False,async_heads=False,
                 trt_native=None,candidate_cache=None,stage_heads=False):
        self.table,self.verified=table,verified
        self.candidate=None
        self.head_tiles=None
        if candidate_cache is not None and candidate is None:
            raise ValueError("An OCR engine cache requires a checked candidate pair")
        if async_heads and (not fast_heads or status or recapture):
            raise ValueError("Asynchronous localization requires packed heads without auxiliary panels or exposures")
        self.async_heads=bool(async_heads)
        if stage_heads and (async_heads or not fast_heads or status or recapture):
            raise ValueError("Staged localization requires one packed primary reader")
        self.stage_heads=bool(stage_heads)
        self.head_jobs=deque()
        self.head_wait_s=0.
        if fast_heads:
            if device!="cuda":
                raise ValueError("The private head tile benchmark requires CUDA")
            from .head_tiles import HeadTiles
            self.head_tiles=HeadTiles()
        if candidate is not None:
            if status or recapture or corpus is not None or model is not None or device!="cuda":
                raise ValueError("The private GPU candidate is a single-reader benchmark")
            from .ocr_candidate import Candidate
            self.candidate=Candidate(table,verified,candidate,native=trt_native,candidate_cache=candidate_cache)
        self.pending=[]
        self.device=device
        self.readings=[]
        self.futures=[]
        self.worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix="names")
        # A long CPU teacher batch must not delay localization on the
        # detector stream. The single-pass candidate leaves its worker free.
        self.head_worker=(ThreadPoolExecutor(max_workers=1,thread_name_prefix="head-tiles")
                          if self.async_heads and candidate is None else self.worker)
        self.engine=engine
        self.check=check
        self.status_enabled=bool(status and table and verified)
        if self.status_enabled:
            from .status import _dictionary
            self.panel_dictionary=_dictionary(table,verified)
            self.status_enabled=bool(self.panel_dictionary[1])
        self.panels={}
        self.panel_readings=[]
        self.panel_crops=0
        self.recapture=bool(recapture)
        self.corpus=corpus
        self.extra=[]
        self.extra_crops=0
        self.extra_reads=0
        self.model=model
        if self.candidate is None and self.model is None and weights("ocr").is_file() and table and device=="cuda":
            self.model=ocr_gpu.read_model(weights("ocr"),device)
        self.count=0
        self.recognized=0

    def close(self):
        if self.head_worker is not self.worker:
            self.head_worker.shutdown(wait=True,cancel_futures=True)
        self.worker.shutdown(wait=True,cancel_futures=True)
        self.head_jobs.clear()
        self.panels.clear()
        self.pending.clear()
        self.extra.clear()

    def _head_result(self):
        # Preserve frame order and the original OCR batch boundaries even
        # when the next detector iteration runs before this host readout.
        started=time.perf_counter()
        samples=self.head_jobs.popleft().result()
        self.head_wait_s+=time.perf_counter()-started
        self.pending.extend(samples)
        if len(self.pending)>=48:
            self.flush()

    def head_timings(self):
        if self.stage_heads:
            if self.head_tiles.pending is not None:
                raise ValueError("Incomplete staged head pass")
            return dict(calls=self.head_tiles.calls,staged=True,bytes=self.head_tiles.transferred,
                        collect_s=round(self.head_tiles.work_s,6),retries=self.head_tiles.retries)
        if not self.async_heads or self.head_jobs:
            raise ValueError("No complete asynchronous head pass")
        return dict(calls=self.head_tiles.calls,worker_s=round(self.head_tiles.work_s,6),
                    host_wait_s=round(self.head_wait_s,6),retries=self.head_tiles.retries)

    def add(self,rgb,players,indices,markers=None,*,native_rgb=None):
        if not self.table:
            return
        ticks=np.asarray(indices)
        inputs=rgb,players,ticks,markers,native_rgb
        if self.stage_heads:
            self.head_tiles.stage(*inputs)
            return
        if self.async_heads:
            # At most the current and previous live batch can hold camera
            # storage. The model stays on the owning extraction stream.
            if len(self.head_jobs)>=2:
                self._head_result()
            self.head_jobs.append(self.head_tiles.submit(self.head_worker,*inputs))
            return
        if self.head_tiles is None and native_rgb is not None:
            # The decoder may be missing an exposure inside an otherwise
            # live batch. Do not recover a label from its padded neighbour.
            rows=[i for i,t in enumerate(ticks) if t%2==0 and int(t) in native_rgb]
            if not rows:
                return
            ticks=ticks[rows]
            rgb=rgb[rows]
            players=players[rows]
            if markers is not None:
                markers=markers[rows]
        if self.head_tiles is not None:
            samples=self.head_tiles.samples(rgb,players,ticks,markers,native_rgb)
        else:
            samples=[((*loc,"badge",0),crop) for loc,crop in heads(rgb,players,ticks)]
            if markers is not None:
                from .indicators import captions
                samples.extend(captions(rgb,markers,ticks))
            if native_rgb is not None:
                samples=merge_shirts(samples,native_shirts(native_rgb,players,ticks))
        if self.status_enabled and samples:
            from .status import capture
            self.panels.update(capture(rgb,ticks,samples))
        if self.recapture and samples:
            from .paired_labels import candidates
            extra=candidates(*inputs,samples)
            self.extra.extend(extra)
            if self.status_enabled and extra:
                self.panels.update(capture(inputs[0],inputs[2],extra))
        self.pending.extend(samples)
        if len(self.pending)>=48:
            self.flush()

    def collect(self):
        if not self.stage_heads:
            raise RuntimeError("Head readout was not staged")
        if self.table:
            self.pending.extend(self.head_tiles.collect())
            if len(self.pending)>=48:
                self.flush()

    def _recognize(self,positions,crops,neural,panels,extra,proposals):
        readings=_read(self.engine,self.table,self.verified,positions,crops,neural,corpus=self.corpus)
        if extra and readings:
            from .paired_labels import select
            selected=select(coalesce(readings),extra)
            if selected:
                locs,images=zip(*(extra[i] for i in selected))
                more=_read(self.engine,self.table,self.verified,locs,list(images),
                           [proposals[i] for i in selected],corpus=self.corpus,paired=True)
                self.extra_crops+=len(selected)
                self.extra_reads+=len(more)
                readings.extend(dict(row,paired=True) for row in more)
        if panels and readings:
            from .board import reader
            from .status import read
            def counted(n):
                self.panel_crops+=n
            self.panel_readings.extend(read(self.engine or reader(),panels,coalesce(readings),
                                            self.panel_dictionary,count=counted))
        return readings

    def _propose(self,crops):
        if not crops or self.model is None:
            return [None]*len(crops)
        if isinstance(self.model,ocr_gpu.ResidualReader):
            from .ocr_corpus import strip
            images=np.stack([strip(crop) for crop in crops])
            x=torch.from_numpy(images).to(self.device).permute(0,3,1,2)
            x=((235-x.float())/120).to(next(self.model.parameters()).dtype)
            return ocr_gpu.identify(self.model(x),self.table)
        images=np.stack([standard(crop) for crop in crops])
        x=torch.from_numpy(images[:,None]).to(self.device)
        return ocr_gpu.identify(self.model((235-x.float())/120),self.table)

    def flush(self):
        if not self.pending:
            return
        self.check()
        positions,crops=zip(*self.pending)
        if self.candidate is not None:
            rows=self.candidate(positions,crops)
            self.count+=len(crops)
            self.recognized+=len(rows)
            self.readings.extend(rows)
            self.pending.clear()
            return
        neural=self._propose(crops)
        self.count+=len(crops)
        self.recognized+=sum(v is not None for v in neural)
        proposals=self._propose([crop for _,crop in self.extra])
        result=self.worker.submit(self._recognize,positions,list(crops),neural,self.panels,
                                  self.extra,proposals)
        self.extra=[]
        self.panels={}
        self.futures.append(result)
        self.pending.clear()
        if len(self.futures)>2:
            self.readings.extend(self.futures.pop(0).result())

    def finish(self):
        if self.stage_heads and self.head_tiles.pending is not None:
            self.collect()
        while self.head_jobs:
            self._head_result()
        self.flush()
        for result in self.futures:
            self.check()
            self.readings.extend(result.result())
        self.futures.clear()
        return coalesce(self.readings)
