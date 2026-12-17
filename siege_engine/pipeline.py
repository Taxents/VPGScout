"""One accelerator owner, overlapped input, two bounded CPU solvers.

Only the coordinator opens a writer. Intermediate media is owned by an
ExitStack and never copied into the evidence library or a report.
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import ExitStack, closing
from dataclasses import dataclass,field
import logging
import multiprocessing
from pathlib import Path
import shutil
import time

from . import analysis, jobs
from .store import canonical, connect, context, digest, write, version


LOG=logging.getLogger("studio")


class CameraRejected(ValueError):
    def __init__(self,message,measurements=None):
        super().__init__(message)
        self.measurements=measurements or {}


class Suspended(InterruptedError):
    """Keep earlier acknowledgements when a later item pauses the batch."""
    def __init__(self,items):
        super().__init__("Analysis paused")
        self.items=items


@dataclass
class Input:
    resources: ExitStack
    source: object
    start: int
    end: int
    sha: str
    key: str
    offset_us: int
    index: list
    camera: str
    tags: tuple
    identity: object = None
    measurements: dict = field(default_factory=dict)
    parts: tuple = ()


def _index(source,start,end,pulse):
    from .vision import decoder
    keys=[]
    for pts,packet,_ in decoder.keyframes(source,pulse=pulse):
        if pts<=start:
            keys=[[pts,packet]]
        elif pts<end:
            keys.append([pts,packet])
        else:
            break
    return keys


def prepare(db,spec,pulse,schedule=None,locator=None):
    from .vision import camera,decoder
    pulse()
    folder=db.parent/"temp"
    start=spec["start"]
    duration=spec["duration"]
    mid=spec["mid"]
    tags=tuple(spec["tags"])
    resources=ExitStack()
    identity=None
    begin=time.monotonic()
    at=begin
    timings={}
    def mark(name):
        nonlocal at
        now=time.monotonic()
        timings[name]=round(now-at,4)
        at=now
    try:
        if "second" in spec:
            if spec["source_type"]!="local_file" or start or duration is not None:
                raise ValueError("A pair requires two complete local recordings")
            one=dict(spec)
            other=one.pop("second")
            two=dict(one,path=other["path"],size=other["size"],mtime=other["mtime"])
            parts=[]
            for item in (one,two):
                part=prepare(db,item,pulse)
                resources.enter_context(part.resources)
                parts.append(part)
            combined=sum(p.source.seconds for p in parts)
            if combined>1800 or parts[0].sha==parts[1].sha:
                raise ValueError("Choose distinct halves totaling at most 30 minutes")
            sha=digest(["local-halves-v1",*[p.sha for p in parts]])
            timings.update(input_s=round(time.monotonic()-begin,4),halves=[p.measurements for p in parts])
            return Input(resources,None,0,0,sha,"pair:"+sha,0,[],"paired",tags,
                         measurements=timings,parts=tuple(parts))
        if spec["source_type"]=="local_file":
            src=decoder.inspect(spec["path"])
            first=src.timestamp(start)
            end=min(src.end,src.timestamp(start+duration)) if duration else src.end
            if end<=first or first<src.first or src.microseconds(end-first)>1800_000_000:
                raise ValueError("Select an existing match window of at most 30 minutes")
            advance=min(29.,max(0.,src.microseconds(end-first)/1e6-15.))
            probe=src.timestamp(start+advance)
            mark("inspect_s")
            screen=camera.screen(src,start=probe,end=min(end,src.timestamp(start+advance+15)),pulse=pulse)
            mark("camera_s")
            if screen.state=="unsupported":
                raise CameraRejected("End-on camera",timings)
            sha=decoder.fingerprint(src,pulse)
            key=sha
            mark("fingerprint_s")
        else:
            from .media import public_vod
            from .media.locator import Locator
            key=spec["vod"]
            if locator is None:
                locator=Locator(key,pulse)
            elif key!=locator.vod:
                raise ValueError("Cached broadcast belongs to another request")
            if not duration:
                _,start,duration,tags=locator.resolve(db,mid,tags if all(tags) else ())
            mark("discovery_s")
            playlist=locator.open()
            mark("playlist_s")
            screen=camera.public(key,start,duration=duration,base=folder,catalog=playlist,pulse=pulse,
                                 pieces=locator.pieces)
            mark("camera_s")
            if screen.state=="unsupported":
                raise CameraRejected("End-on camera",timings)
            if schedule:
                identity=schedule(mid,spec['roster_sha'])
            item=resources.enter_context(public_vod.recording(
                key,start,duration,base=folder,catalog=playlist,pulse=pulse,pieces=locator.pieces))
            src,first,end,sha=item.src,item.start,item.end,item.sha
            mark("download_s")
            timings["download_bytes"]=item.bytes
            timings["transferred_bytes"]=locator.pieces.transferred
            timings["reused_segments"]=locator.pieces.hits
            timings["segment_retries"]=locator.pieces.retries
            timings["discovery_samples"]=len(locator.readings)
            locator.pieces.clear()
        keys=_index(src,first,end,pulse)
        mark("keyframes_s")
        timings.update(input_s=round(time.monotonic()-begin,4),camera=screen.state,
                       width=src.width,height=src.height,rate=[src.rate_num,src.rate_den])
        return Input(resources,src,first,end,sha,key,round(start*1e6),keys,screen.state,tuple(tags),
                     identity,timings)
    except BaseException as exc:
        if hasattr(exc,"measurements") and isinstance(exc.measurements,dict):
            exc.measurements={**timings,**exc.measurements}
        resources.close()
        raise


def check_vocabulary(c,mid,expected):
    """A handle can change or expire while a long job is still running."""
    from .vision import name_reader
    current=name_reader.vocabulary_sha(*name_reader.aliases(c,context(c,mid)))
    if current!=expected:
        raise jobs.Cancelled("Fixture handles changed during analysis")


def safe_message(exc):
    if isinstance(exc,CameraRejected):
        return "End-on camera obscures the field"
    if isinstance(exc,PermissionError):
        return "Recording unavailable or restricted"
    if isinstance(exc,FileNotFoundError):
        return "Source or runtime file missing"
    if isinstance(exc,InterruptedError):
        return "Analysis paused"
    if getattr(exc,"measurements",{}).get("transfer_error")=="playback_unavailable":
        return "Public playback unavailable for this recording"
    if isinstance(exc,ValueError):
        return "Check the selected recording and fixture window"
    if isinstance(exc,OSError):
        return "Media or network unavailable"
    return "Analysis interrupted"


class Pipeline:
    def __init__(self,db,stop,*,backend="auto",progress=lambda update:None,roster=None,profile=False):
        # A development harness may subscribe to pre-roster OCR observations.
        # This is deliberately not exposed through the worker's IPC API.
        self.ocr_capture=None
        self.extra_views=False
        self.db=Path(db)
        self.root=self.db.parent
        self.stop=stop
        self.notify=progress
        self.backend=backend
        self.roster=roster
        self.profile=profile
        self.extractor=None
        self.ocr=None
        self.vision_profile=None
        self.candidate_cache=None
        self.pool=None
        self.last=0

    def close(self):
        if self.pool:
            self.pool.shutdown(wait=True,cancel_futures=True)
            self.pool=None
        self.release_device()

    def release_device(self):
        """Only the video owner may release the model cache after a pause."""
        import sys
        if self.extractor is None and self.ocr is None and self.vision_profile is None:
            return
        gpu=getattr(self.extractor,"device",None)=="cuda"
        if self.candidate_cache is not None:
            self.candidate_cache.close()
            self.candidate_cache=None
        torch=sys.modules.get("torch")
        if self.vision_profile is not None:
            if gpu and torch is not None and torch.cuda.is_initialized():
                torch.cuda.synchronize()
            self.vision_profile.native.close()
        self.extractor=None
        self.ocr=None
        self.vision_profile=None
        if gpu and torch is not None and torch.cuda.is_initialized():
            import gc
            from .vision import ops,indicators,hud_alignment
            ops._tilted_grid.cache_clear()
            indicators.vocabulary.cache_clear()
            hud_alignment._grid.cache_clear()
            gc.collect()
            torch.cuda.empty_cache()

    def check(self):
        if self.stop.is_set():
            raise InterruptedError("Suspended")
        now=time.monotonic()
        if now>=self.last:
            if shutil.disk_usage(self.root).free < 5*1024**3:
                raise OSError("Low disk space")
            if self.extractor is not None and self.extractor.device=="cuda":
                import torch
                if torch.cuda.memory_reserved(0)>9*1024**3:
                    raise MemoryError("Accelerator budget exceeded")
            self.last=now+.25

    def workers(self):
        if self.pool is None:
            self.pool=ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context("spawn"),
                                          initializer=analysis.initialize,initargs=(self.stop,))
        return self.pool

    def prime(self):
        # Launch both children before starting the input reader or CUDA.
        # Windows can otherwise block in process startup when a synchronous
        # pipe read is outstanding on an inherited standard handle.
        pool=self.workers()
        pending=[pool.submit(analysis.ready) for _ in range(2)]
        try:
            return [task.result(timeout=20) for task in pending]
        except BaseException:
            if hasattr(pool,"kill_workers"):
                pool.kill_workers()
            else:
                pool.shutdown(wait=False,cancel_futures=True)
            self.pool=None
            raise

    def _capture(self,c,job,source,progress):
        if source.parts:
            from .media.halves import assemble
            data=[]
            for number,part in enumerate(source.parts):
                # The single-file callback reports (percent, stage), already
                # scaled into 10..76. Allocate half that span to each file.
                def update(percent,stage,index=number):
                    progress(10+33*index+(percent-10)//2,stage)
                ctx,obs=self._capture_part(c,job,part,update)
                data.append((part.sha,obs))
            return ctx,assemble(data,ctx)
        return self._capture_part(c,job,source,progress)

    def _sensors(self):
        import torch
        from .vision import deployment,extractor
        self.check()
        torch.set_num_threads(2)
        if self.backend=="auto" and self.ocr_capture is None:
            self.vision_profile=deployment.open_profile()
        if self.vision_profile is not None:
            self.check()
            self.extractor=self.vision_profile.extractor(self.check,extra_views=self.extra_views)
        else:
            self.extractor=extractor.Extractor(backend=self.backend,check=self.check,batch=9,
                        field_motion=True,overlap=True,fused=True,native_heads=True,align_hud=True,
                        edge_ball=True)

    def _capture_part(self,c,job,source,progress):
        from .vision import decoder,name_reader,board,deployment
        if self.extractor is None:
            self._sensors()
        e=self.extractor
        ctx=context(c,job.mid)
        if ctx["sha"]!=job.spec["roster_sha"]:
            raise jobs.Cancelled("Roster changed")
        table,verified=name_reader.aliases(c,ctx)
        corpus=self.ocr_capture(job,source,ctx) if self.ocr_capture is not None else None
        options=self.vision_profile.reader() if self.vision_profile is not None else {}
        if self.vision_profile is not None:
            from .vision.ocr_candidate import CandidateCache
            if self.candidate_cache is None:
                self.candidate_cache=CandidateCache()
            options["candidate_cache"]=self.candidate_cache
        offset=None
        if (job.spec["source_type"]=="local_file" and source.index
                and source.start>source.source.first and e.decode in ("nv","threaded")):
            pts,packet=source.index[0]
            if pts<=source.start:
                offset=packet
        with ExitStack() as stack:
            e.names=name_reader.NameReader(table,verified,device=e.device,model=self.ocr,check=self.check,
                                          corpus=corpus,**options)
            stack.callback(e.names.close)
            self.ocr=e.names.model
            forms=None
            if not any(source.tags):
                from siege_ai_v2.scouting_sources import fixture_tags,match_tags
                forms=match_tags(ctx["teams"],forms=fixture_tags(self.db,job.mid))
            e.board=board.Board(ctx["teams"],ctx["score"],tags=source.tags,forms=forms)
            stack.callback(e.board.close)
            def update(i,n):
                self.check()
                progress(10+int(66*i/n),"Reading match")
            # Launch dual-side pre-match lobby probe concurrently during GPU extraction (0.0s wall-clock overhead!)
            lobby_future = None
            lobby_pool = None
            try:
                from concurrent.futures import ThreadPoolExecutor
                from .media.lobby_probe import probe_dual_side_lobbies
                lobby_pool = ThreadPoolExecutor(max_workers=1)
                lobby_future = lobby_pool.submit(
                    probe_dual_side_lobbies,
                    self.db,
                    ctx,
                    primary_kind=job.spec["source_type"],
                    primary_key=source.key,
                    primary_start_s=float(source.offset_us) / 1e6,
                    local_path=job.spec.get("path"),
                    pulse=self.check,
                )
            except Exception:
                lobby_future = None
            try:
                obs=e.extract(source.source,job.mid,start=source.start,end=source.end,progress=update,
                              profile=self.profile,packet_offset=offset)
            except BaseException:
                # Never reuse a partially enqueued OCR call or a cache
                # invalidated by a pause or failed camera read.
                if self.candidate_cache is not None:
                    self.candidate_cache.close()
                    self.candidate_cache=None
                if lobby_pool is not None:
                    lobby_pool.shutdown(wait=False, cancel_futures=True)
                raise
            finally:
                e.names=e.board=None
        kind=job.spec["source_type"]
        obs.meta["vocabulary_sha"]=name_reader.vocabulary_sha(table,verified)
        if self.vision_profile is not None:
            obs.meta["vision_package"]=deployment.SHA
        obs.meta.update(vod=source.key if kind=="twitch_vod" else "",start_us=source.offset_us)
        if lobby_future is not None:
            try:
                lobby_info = lobby_future.result(timeout=15.0)
                if lobby_info:
                    obs.meta["lobby_side"] = lobby_info["side"]
                    obs.meta["lobby_role_locks"] = lobby_info["role_locks"]
                    if lobby_info.get("sides_map"):
                        obs.meta["lobby_sides_map"] = lobby_info["sides_map"]
            except Exception:
                pass
            finally:
                if lobby_pool is not None:
                    lobby_pool.shutdown(wait=False)
        if corpus is not None:
            corpus.finish(obs)
        with write(c):
            job.inputs(c)
            decoder.save_segment(c,source.source,job.mid,source.start,source.end,source.sha,source.index,
                                 camera=source.camera,source_key=source.key,source_type=kind,
                                 layout=obs.meta["layout"],score=obs.meta["board"].get("observed_score"))
        return ctx,obs

    def _complete(self,c,job,run,report):
        from .publication import publish,stage,Conflict
        self.check()
        prior=c.execute("""SELECT r.revision_sha,r.supported_ticks,r.live_ticks,r.direct_ticks,
                             r.max_gap_ticks,(SELECT count(*) FROM active_video_credits
                             WHERE match_id=r.match_id) FROM video_active JOIN match_video_runs r
                       USING(match_id,revision_sha) WHERE match_id=?""",(job.mid,)).fetchone()
        status=run.header[-2]
        reason=", ".join(report["issues"]) or "Player observations indexed"
        if prior and run.published and prior[0]!=run.revision:
            _,supported,live,direct,gap,credits=prior
            candidate=report["quality"]
            if (candidate["live"]<.98*live or candidate["supported"]*live<supported*candidate["live"]
                    or candidate["longest"]>gap or candidate["direct"]*live<direct*candidate["live"]
                    or len(run.credits)<credits):
                status="REVIEW"
                reason="Existing evidence retained"
        revision=version(c)
        def guard(db):
            self.check()
            job.inputs(db)
            if report.get("vocabulary_sha"):
                check_vocabulary(db,job.mid,report["vocabulary_sha"])
            if version(db)!=revision:
                raise Conflict("Publication changed during analysis")
        def acknowledge(db):
            job.finish(db,status,reason)
        if status=="REVIEW" and run.published:
            # Staged alternatives remain auditable but never silently replace
            # stronger evidence. No decision or cached metric is touched.
            stage(c,self.root,run)
            with write(c):
                guard(c)
                acknowledge(c)
        else:
            publish(c,self.root,[run],guard=guard,before_commit=acknowledge)
        return dict(id=job.id,mid=job.mid,state=status,revision=run.revision,detail=reason,**report)

    def drain(self,c,owner,*,limit=2,selected=None,locator=None,heartbeat=None):
        """One range prefetch and at most two pending solvers, in submission order."""
        if not 1<=limit<=16:
            raise ValueError("Invalid job limit")
        if locator is not None and (limit!=1 or selected is None):
            raise ValueError("A checked broadcast must be bound to one job")
        results=[]
        active={}
        measurements={}
        pending=deque()
        fetched=[]
        def update(job,percent,message,force=False):
            self.check()
            now=time.monotonic()
            if not force and now-active[job.id][1]<1.5:
                return
            if heartbeat is not None:
                heartbeat()
            job.progress(c,percent,message)
            active[job.id]=(job,now,percent,message)
            self.notify(dict(id=job.id,mid=job.mid,progress=percent,stage=message))
            for other,at,pct,label in list(active.values()):
                if now-at>=20 and other.id!=job.id:
                    other.progress(c,pct,label)
                    active[other.id]=(other,now,pct,label)
        def claim():
            self.check()
            job=jobs.claim(c,owner,selected=selected)
            if not job:
                return
            start=time.monotonic()
            measurements[job.id]={"started":start}
            active[job.id]=(job,start,0,"Opening recording")
            update(job,3,"Checking camera and clock",True)
            schedule = (lambda mid,sha:profiles.submit(self.roster,mid,sha)) if self.roster else None
            future=reader.submit(prepare,self.db,job.spec,self.check,schedule,locator)
            fetched.append(future)
            return job,future,start
        def wait(job,future,pct,message):
            while True:
                self.check()
                try:
                    return future.result(timeout=.75)
                except FutureTimeout:
                    if future.done():
                        return future.result()
                    update(job,pct,message)
        def failed(job,exc):
            if isinstance(exc,InterruptedError) and not isinstance(exc,jobs.Cancelled):
                raise exc
            state=("REJECTED_CAMERA" if isinstance(exc,CameraRejected) else
                   "CANCELLED" if isinstance(exc,jobs.Cancelled) else "FAILED")
            message=safe_message(exc)
            LOG.warning("job=%s mid=%s state=%s error=%s",job.id,job.mid,state,type(exc).__name__)
            try:
                with write(c):
                    job.finish(c,state,message)
            except jobs.Cancelled:
                state="CANCELLED"
            record=measurements.pop(job.id)
            elapsed=round(time.monotonic()-record.pop("started"),4)
            record.update(getattr(exc,"measurements",{}))
            results.append(dict(id=job.id,mid=job.mid,state=state,detail=message,
                                seconds=elapsed,error=type(exc).__name__,stages=record))
            active.pop(job.id,None)
        def finish():
            job,task,started=pending.popleft()
            try:
                run,report=wait(job,task,85,"Reconstructing play")
                update(job,96,"Indexing player evidence",True)
                publishing=time.monotonic()
                result=self._complete(c,job,run,report)
                record=measurements.pop(job.id)
                record.pop("started")
                record.update(report.pop("solver_stages",{}))
                result.pop("solver_stages",None)
                record["publication_s"]=round(time.monotonic()-publishing,4)
                result["stages"]=record
                result["seconds"]=round(time.monotonic()-started,3)
                results.append(result)
                active.pop(job.id,None)
            except Exception as exc:
                failed(job,exc)
        try:
            with (ThreadPoolExecutor(max_workers=1,thread_name_prefix="input") as reader,
                  ThreadPoolExecutor(max_workers=1,thread_name_prefix="handles") as profiles):
                next_item=claim()
                for i in range(limit):
                    if next_item is None:
                        break
                    job,fetch,started=next_item
                    next_item=claim() if i+1<limit else None
                    try:
                        source=wait(job,fetch,6,"Indexing source")
                        with source.resources:
                            record=measurements[job.id]
                            record.update(source.measurements)
                            if source.identity:
                                wait(job,source.identity,9,"Checking fixture handles")
                            update(job,10,"Reading match",True)
                            reading=time.monotonic()
                            ctx,obs=self._capture(c,job,source,lambda p,s:update(job,p,s))
                            record.update(extraction_s=round(time.monotonic()-reading,4),
                                          reserved_bytes=obs.meta.get("peak_reserved"),
                                          vision_package=obs.meta.get("vision_package"),
                                          hud=obs.meta.get("hud_alignment"),
                                          ocr_reads=len(obs.reads),ball_model=obs.meta["model"])
                            if self.profile:
                                record["sensors"]=obs.meta["timings"]
                        update(job,80,"Reconstructing play",True)
                        from .tracking.revision import previous_record
                        previous=previous_record(c,ctx,source.key,job.spec["source_type"],source.sha)
                        task=self.workers().submit(analysis.reconstruct,self.root,ctx,obs,
                                 job.spec["source_type"],source.key,source.sha,job.key,time.monotonic()-started,previous)
                        pending.append((job,task,started))
                        del obs
                    except Exception as exc:
                        failed(job,exc)
                    if len(pending)>=2 or (pending and pending[0][1].done()):
                        finish()
                while pending:
                    finish()
        except InterruptedError as exc:
            raise Suspended(results) from exc
        finally:
            for _,task,_ in pending:
                task.cancel()
            for future in fetched:
                if future.done() and not future.cancelled() and future.exception() is None:
                    future.result().resources.close()
            # If shutdown, game launch or a crash occurs, keep unfinished work
            # queueable. A superseding pause or changed lease always wins.
            for job,*_ in active.values():
                try:
                    with write(c):
                        job.finish(c,"QUEUED","Waiting to resume")
                except jobs.Cancelled:
                    pass
        return results
