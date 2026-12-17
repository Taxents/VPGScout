"""Local JSON-RPC worker for Siege Studio. Stdio only, no network listener."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import logging
from logging.handlers import RotatingFileHandler
import multiprocessing
import os
from pathlib import Path
import sys
import threading
import time

from . import SCHEMA,__version__
from . import jobs
from .store import canonical,connect,context,install,version,write

LOG=logging.getLogger("studio")


class Watchdog:
    def __init__(self,test=None):
        if test is None:
            from siege_ai_v2.hls_streamer import is_fc27_running
            test=is_fc27_running
        self.test=test
        self.stop=multiprocessing.get_context("spawn").Event()
        self.closed=threading.Event()
        self.gaming=True
        self.manual=False
        self.on_hold=None
        self.guard=threading.Lock()
        self.stop.set()
        self.poll()
        self.watcher=threading.Thread(target=self.monitor,name="fc-guard",daemon=True)
        self.watcher.start()

    def apply(self):
        if self.gaming or self.manual or self.closed.is_set():
            self.stop.set()
        else:
            self.stop.clear()

    def poll(self):
        try:
            active=bool(self.test())
        except Exception:
            active=True
        with self.guard:
            self.gaming=active
            self.apply()

    def monitor(self):
        while not self.closed.wait(2.):
            self.poll()
            if self.stop.is_set() and self.on_hold:
                try:
                    self.on_hold()
                except Exception as exc:
                    LOG.warning("Could not release paused models (%s)",type(exc).__name__)

    def pause(self,paused):
        with self.guard:
            self.manual=bool(paused)
            self.apply()

    def close(self):
        self.closed.set()
        self.stop.set()
        self.watcher.join(timeout=5.)


class Service:
    def __init__(self,db,notify=lambda update:None,*,game_test=None):
        self.db=Path(db).resolve(strict=True)
        self.notify=notify
        self.worker=None
        self.watchdog=Watchdog(game_test)
        self.video=threading.Lock()
        self.scan=threading.Lock()
        self.provider=None
        self.checked_highlights=False
        self.started=time.monotonic()
        self.watchdog.on_hold=self._release_idle
        # A standby connection must not migrate or repair someone else's queue.
        with closing(connect(self.db,read_only=True)) as c:
            if version(c,"video_schema")!=SCHEMA:
                raise RuntimeError("Migrate the Studio library before launching the worker")
        # Non-blocking initial pull from VPGScout Cloud Master DB on startup.
        threading.Thread(target=self._initial_cloud_sync,name="cloud-sync-init",daemon=True).start()

    def _initial_cloud_sync(self):
        try:
            from .cloud.sync import sync_from_cloud, sync_published_to_cloud
            with closing(connect(self.db)) as c:
                res=sync_from_cloud(c)
                if res.get("applied"):
                    LOG.info("cloud startup sync applied=%s seq=%s",res["applied"],res.get("next_seq"))
            up=sync_published_to_cloud(self.db, limit=25)
            if up.get("uploaded") or up.get("failed"):
                LOG.info("cloud upload backlog uploaded=%s skipped=%s failed=%s",
                         up.get("uploaded"),up.get("skipped"),up.get("failed"))
        except Exception as exc:
            LOG.info("cloud startup sync skipped (%s)",type(exc).__name__)

    def close(self):
        self.watchdog.close()
        if self.provider:
            self.provider.close()
        if self.worker:
            self.worker.close()

    def _release_idle(self):
        """Drop the cached accelerator memory even if there is no queued job."""
        if self.worker and self.video.acquire(False):
            try:
                if self.watchdog.stop.is_set():
                    self.worker.release_device()
            finally:
                self.video.release()

    def _handles(self,mid,sha):
        """Share pacing and cooldown with league sync. Local VODs stay offline."""
        from .vpg.importer import Provider
        if self.watchdog.stop.is_set() or not self.scan.acquire(timeout=1):
            return 0
        try:
            if self.provider is None:
                self.provider=Provider()
            with closing(connect(self.db)) as c:
                params=dict(action="fixture_handles",mid=mid,roster_sha=sha)
                return self.provider.request(c,params,self.watchdog.stop)
        except (ValueError,OSError,RuntimeError) as exc:
            if self.watchdog.stop.is_set():
                raise InterruptedError("Suspended") from None
            LOG.info("Using cached fixture handles for %s (%s)",mid,type(exc).__name__)
            return 0
        finally:
            self.scan.release()

    def pipeline(self):
        if not self.worker:
            from .pipeline import Pipeline
            self.worker=Pipeline(self.db,self.watchdog.stop,progress=self.notify,roster=self._handles)
        return self.worker

    def status(self,c):
        rows=dict(c.execute("SELECT state,count(*) FROM studio_video_jobs GROUP BY state"))
        return dict(version=__version__,schema=SCHEMA,video_revision=version(c),jobs=rows,
                    game=self.watchdog.gaming,paused=self.watchdog.manual,
                    busy=self.video.locked(),uptime=round(time.monotonic()-self.started,3))

    def _index_legacy(self,c,mid):
        from .publication import publish
        from .scouting.run import archived
        from .store import context
        p=self.db.parent/"scouting-evidence"/str(mid)
        if not (p/"refresh.json").is_file():
            return
        receipt=json.loads((p/"refresh.json").read_bytes())
        ctx=context(c,mid)
        if c.execute("""SELECT 1 FROM video_active JOIN match_video_runs USING(match_id,revision_sha)
                    WHERE match_id=? AND json_extract(evidence_json,'$.diagnostics.origin')='presentation'
                      AND roster_sha=?""",(mid,ctx["sha"])).fetchone():
            return
        if c.execute("""SELECT 1 FROM video_active JOIN match_video_runs USING(match_id,revision_sha)
                    WHERE match_id=? AND report_key=? AND roster_sha=?""",(mid,receipt["key"],ctx["sha"])).fetchone():
            return
        run=archived(self.db.parent,ctx,p)
        return publish(c,self.db.parent,[run])

    def _window(self,c,owner,mid,progress,*,vod=None,tags=(),window=None):
        """Bind discovery, preflight and dense processing to one source."""
        from .media.locator import located
        pipeline=self.pipeline()
        # Opportunistically sync EA Pro Clubs proName aliases for both clubs (24h cached, non-blocking)
        try:
            frow = c.execute(
                "SELECT home_team, home_slug, away_team, away_slug, season FROM fixtures WHERE match_id=?",
                (mid,),
            ).fetchone()
            if frow:
                from .vpg.ea_proclubs import ensure_ea_club_aliases
                with write(c):
                    ensure_ea_club_aliases(
                        c,
                        [(frow[0] or "", frow[1] or ""), (frow[2] or "", frow[3] or "")],
                        season=frow[4] or "",
                    )
        except Exception:
            pass
        with located(self.db,mid,pipeline.check,vod=vod,tags=tags,window=window) as (spec,locator):
            key,start,duration,labels=spec
            request=jobs.submit(c,mid,vod=key,start=start,duration=duration,tags=labels)
            if request["state"]=="QUEUED":
                pipeline.drain(c,owner,limit=1,selected=request["id"],locator=locator,heartbeat=progress)
            row=c.execute("SELECT state,detail,source_key FROM studio_video_jobs WHERE id=? AND match_id=?",
                          (request["id"],mid)).fetchone()
            progress()
            if not row:
                raise InterruptedError("Job superseded")
            state,detail,report=row
            if state=="PUBLISHED":
                # The durable job may refer to a now-superseded report.
                active=c.execute("""SELECT revision_sha FROM video_active JOIN match_video_runs
                        USING(match_id,revision_sha) WHERE match_id=? AND source_key=? AND report_key=?
                        AND roster_sha=?""",(mid,key,report,context(c,mid)["sha"])).fetchone()
                if active:
                    return spec,state,request["existing"],active[0]
                state="REVIEW"
            if state=="FAILED":
                if detail=="Recording unavailable or restricted":
                    from siege_ai_v2.scouting_sources import NotPublic
                    raise NotPublic(detail)
                if detail=="Media or network unavailable":
                    raise OSError(detail)
            return spec,state,request["existing"],None

    def _automatic(self,c,owner):
        from siege_ai_v2 import scouting_dispatch as dispatch,scouting_gate
        def processor(db,mid,view,progress):
            self.pipeline().check()
            try:
                from .cloud.sync import fetch_and_apply_cloud_match
                cloud_hit=fetch_and_apply_cloud_match(c,mid)
                if cloud_hit:
                    progress(100,"Loaded verified match from VPGScout Cloud")
                    return dict(
                        status="complete",
                        vod=view.get("vod") or "",
                        start=0,
                        revision=f"cloud:{cloud_hit['engine_version']}:{cloud_hit['sync_seq']}",
                        login=view.get("login"),
                        fast=True,
                        existing=True,
                        cloud=True,
                    )
            except Exception:
                pass
            progress(8,"Matching clubs and clock")
            spec,state,existing,revision=self._window(c,owner,mid,progress,vod=view["vod"])
            if state=="PUBLISHED":
                return dict(status="complete",vod=spec[0],start=spec[1],revision=revision,
                            login=view.get("login"),fast=True,existing=existing)
            if state=="REJECTED_CAMERA":
                raise scouting_gate.Withheld("End-on camera obscures the field")
            if state in ("QUEUED","PROCESSING","PAUSED","CANCELLED"):
                raise InterruptedError("Waiting for a source")
            detail_row = c.execute(
                "SELECT COALESCE(detail,'Saved for review') FROM studio_video_jobs WHERE match_id=? ORDER BY id DESC LIMIT 1",
                (mid,),
            ).fetchone()
            reason = detail_row[0] if detail_row else "Saved for review"
            return dict(status="review", vod=spec[0], start=spec[1], reason=reason, login=view.get("login"))
        result=dispatch.dispatch(c,self.db,self.db.parent/"runs","full",owner,
                                 processor=processor)
        if result.get("status")=="DONE" and result.get("existing"):
            self._index_legacy(c,result["match_id"])
        return result

    def manual(self,c,request):
        """Run an existing durable report request. IPC never supplies command lines."""
        from siege_ai_v2.queue_lease import worker_lock
        from siege_ai_v2 import scouting_sources as sources,scouting_gate,scouting_intake
        from .publication import reconcile
        from types import SimpleNamespace
        if self.watchdog.stop.is_set() or not self.video.acquire(False):
            return dict(code=75)
        try:
            with worker_lock(self.db) as owner:
                if not owner:
                    return dict(code=75)
                jobs.recover(c,owner)
                row=c.execute("""SELECT folder,revision,broadcast FROM report_jobs
                    WHERE id=? AND state='Running'""",(int(request),)).fetchone()
                if not row:
                    raise ValueError("Request is no longer active")
                folder,revision,broadcast=row
                mid=0
                def progress(percent=None,message=None):
                    self.pipeline().check()
                    if message:
                        self.notify(dict(id=request,mid=mid,progress=percent or 0,stage=message))
                code=0
                if broadcast:
                    match,vod,start,duration,home,away=broadcast.split()
                    mid=int(match)
                    jobs.allowed(c,mid)
                    window=None if start==duration=="auto" else (int(start),int(duration))
                    progress(3,"Matching scoreboard and fixture")
                    spec,state,_,_=self._window(c,owner,mid,progress,tags=(home,away),
                                                vod=None if vod=="auto" else vod,window=window)
                    vod,start,duration,tags=spec
                    if state in ("CANCELLED","REJECTED_CAMERA"):
                        return dict(code=4)
                    if state in ("QUEUED","PROCESSING","PAUSED"):
                        return dict(code=75)
                    if state!="PUBLISHED":
                        code=3
                else:
                    if folder:
                        from siege_ai_v2 import scouting_pipeline as legacy
                        try:
                            legacy.pipeline(self.db,[Path(folder)],progress,False,revision)
                        except legacy.NoWindows:
                            code=3
                    reconcile(c)
                    # Re-evaluate only changed receipts. Preserve newer native runs.
                    for receipt in sorted((self.db.parent/"scouting-evidence").glob("*/refresh.json")):
                        if receipt.parent.name.isdigit():
                            mid=int(receipt.parent.name)
                            progress(85,"Checking archived evidence")
                            self._index_legacy(c,mid)
                progress(99,"Updating scouting profiles")
                from .media.clips import materialize
                clips=materialize(c,self.db.parent,pulse=self.pipeline().check,limit=3)
                return dict(code=code,clips=clips)
        except InterruptedError:
            return dict(code=75)
        except sources.NotPublic:
            return dict(code=6)
        except sources.SourceRequired:
            return dict(code=7)
        except sources.TagsRequired:
            return dict(code=8)
        except (ValueError,scouting_gate.Withheld):
            return dict(code=4)
        finally:
            self.video.release()
            if self.watchdog.stop.is_set():
                self._release_idle()

    def work(self,c,params):
        from siege_ai_v2.queue_lease import worker_lock
        if self.watchdog.stop.is_set():
            return dict(status="PAUSED_GAMING" if self.watchdog.gaming else "PAUSED")
        if not self.video.acquire(False):
            return dict(status="IDLE",reason="Busy")
        try:
            with worker_lock(self.db) as owner:
                if not owner:
                    return dict(status="IDLE",reason="Another worker owns the queue")
                jobs.recover(c,owner)
                if c.execute("SELECT 1 FROM studio_video_jobs WHERE state='QUEUED' LIMIT 1").fetchone():
                    rows=self.pipeline().drain(c,owner,limit=int(params.get("limit",2)))
                    if rows:
                        state=("DONE" if any(r["state"]=="PUBLISHED" for r in rows) else rows[-1]["state"])
                        result=dict(status=state,items=rows)
                    else:
                        result=dict(status="IDLE")
                elif params.get("automatic"):
                    result=self._automatic(c,owner)
                else:
                    result=dict(status="IDLE")
                if result["status"]=="IDLE" and params.get("automatic") and not self.watchdog.stop.is_set():
                    from .replay import next_replay
                    update=next_replay(c,self.db,pulse=self.pipeline().check)
                    if update:
                        result=dict(status="DONE",match_id=update["mid"],replay=update)
                if (result["status"]=="DONE" or (result["status"]=="IDLE" and params.get("automatic"))) and not self.watchdog.stop.is_set():
                    from .media.clips import materialize
                    clips=materialize(c,self.db.parent,pulse=self.pipeline().check,limit=3,
                                      recover=not self.checked_highlights)
                    self.checked_highlights=True
                    if clips:
                        result["clips"]=clips
                        if any(row["ready"] for row in clips):
                            result["status"]="DONE"
                return result
        except InterruptedError as exc:
            return dict(status="PAUSED_GAMING" if self.watchdog.gaming else "PAUSED",
                        items=getattr(exc,"items",[]))
        finally:
            self.video.release()
            if self.watchdog.stop.is_set():
                self._release_idle()

    def handle(self,method,params):
        with closing(connect(self.db)) as c:
            if method in ("status","ping"):
                return self.status(c)
            if method=="manual":
                return self.manual(c,params["request"])
            if method=="work":
                return self.work(c,params)
            if method=="submit":
                return jobs.submit(c,**params)
            if method in ("pause","resume"):
                if params.get("id"):
                    return dict(changed=jobs.pause(c,int(params["id"]),resume=method=="resume"))
                self.watchdog.pause(method=="pause")
                return self.status(c)
            if method=="decision":
                from .publication import Decision,decide
                return decide(c,Decision(**params))
            if method=="alias":
                from .scouting.avatar_aliases import upsert_alias,revoke_alias
                action=str(params.get("action","confirm"))
                with write(c):
                    if action=="revoke":
                        n=revoke_alias(c,params["alias"],int(params["uid"]))
                        return dict(revoked=n)
                    ok=upsert_alias(c,params["alias"],int(params["uid"]),
                                    club_slug=str(params.get("club_slug","")),
                                    season=str(params.get("season","")),
                                    proof_type="manual",
                                    proof_match_id=int(params.get("mid",0)),
                                    confidence=1.0,user_confirmed=True)
                    return dict(saved=ok)
            if method=="label_window":
                with write(c):
                    cur=c.execute(
                        """INSERT INTO validation_windows(
                               match_id,tick_start,tick_end,task_type,split,
                               model_pred_json,human_label_json,reviewer_id,adjudicated
                           ) VALUES(?,?,?,?,?,?,?,?,1)""",
                        (int(params["mid"]),int(params["tick_start"]),int(params["tick_end"]),
                         str(params.get("task_type","event")),str(params.get("split","train")),
                         canonical(params.get("model_pred",{})),canonical(params.get("human_label",{})),
                         str(params.get("reviewer","owner"))))
                    return dict(window_id=int(cur.lastrowid))
            if method=="backfill_tactics":
                from .tactics.backfill import backfill_all_active
                return backfill_all_active(c,self.db.parent)
            if method=="ea_sync":
                from .vpg.ea_proclubs import sync_club_ea
                with write(c):
                    return sync_club_ea(c,str(params["club_name"]),
                                        club_slug=str(params.get("club_slug","")),
                                        season=str(params.get("season","")))
            if method=="fuse_povs":
                from .media.multi_pov import fuse_stored_match_runs
                return fuse_stored_match_runs(c,self.db.parent,int(params["mid"]))
            if method=="golden_benchmark":
                from .benchmarks.golden_suite import evaluate_db
                return evaluate_db(self.db)
            if method=="scan_local_vods":
                from .media.discovery_v6 import scan_local_recordings
                folders = params.get("folders")
                hits = scan_local_recordings(c, folders=folders)
                return dict(matches=[h.__dict__ for h in hits])
            if method=="index":
                return self._index_legacy(c,int(params["mid"])) or {"changed":0}
            if method=="export":
                from .export import standalone
                return standalone(c,self.db.parent,int(params["mid"]),params["revision"])
            if method=="clips":
                if self.watchdog.stop.is_set():
                    return dict(status="PAUSED_GAMING")
                from .media.clips import materialize
                with self.video:
                    return materialize(c,self.db.parent,pulse=self.pipeline().check,limit=3)
            if method=="vpg":
                from .vpg.importer import Provider
                with self.scan:
                    if self.watchdog.stop.is_set():
                        raise RuntimeError("VPG sync is paused")
                    if self.provider is None:
                        self.provider=Provider()
                    return self.provider.request(c,params,self.watchdog.stop)
            if method=="cloud_sync":
                from .cloud.sync import sync_from_cloud
                return sync_from_cloud(c,base_url=params.get("url"),limit=int(params.get("limit",100)))
            if method in ("matchday","sync","scan"):
                if self.watchdog.stop.is_set():
                    return dict(paused=True,checked=0,more=True)
                from siege_ai_v2.auto_queue import scan_tracked_leagues
                from .publication import reconcile
                with self.scan:
                    results=scan_tracked_leagues(self.db,manual=method=="sync",matchday=method=="matchday")
                    reconcile(c)
                    try:
                        from .cloud.sync import sync_from_cloud
                        cloud_res=sync_from_cloud(c)
                        if isinstance(results,dict):
                            results["cloud_applied"]=int(cloud_res.get("applied") or 0)
                    except Exception:
                        pass
                    try:
                        from .cloud.sync import sync_published_to_cloud
                        up=sync_published_to_cloud(self.db, limit=25)
                        if isinstance(results,dict):
                            results["cloud_uploaded"]=int(up.get("uploaded") or 0)
                    except Exception:
                        pass
                    return results
            raise LookupError("Unknown request")


def serve(db,source,sink):
    output_lock=threading.Lock() # serialized delivery of progress and replies
    def send(payload):
        with output_lock:
            sink.write(canonical(dict(jsonrpc="2.0",**payload))+"\n")
            sink.flush()
    def notify(update):
        send(dict(method="progress",params=update))
    service=Service(db,notify)
    def respond(message):
        identifier=message.get("id")
        method=message.get("method")
        started=time.monotonic()
        try:
            result=service.handle(method,message.get("params",{}))
            send(dict(id=identifier,result=result))
            LOG.info("method=%s elapsed=%.3f",method,time.monotonic()-started)
        except Exception as exc:
            from .pipeline import safe_message
            code=-32601 if type(exc) is LookupError else -32602 if isinstance(exc,(TypeError,ValueError)) else -32000
            # Avoid credentials, signed media URLs, player names and local paths.
            import traceback
            frames=traceback.extract_tb(exc.__traceback__)[-5:]
            LOG.error("method=%s error=%s trace=%s",method,type(exc).__name__,
                      " ".join(f"{Path(f.filename).name}#{f.lineno}" for f in frames))
            send(dict(id=identifier,error=dict(code=code,message=safe_message(exc),kind=type(exc).__name__)))
    try:
        # Keep a separate control lane for pause, status and identity repair
        # while a long extraction or matchday sync is running.
        with (ThreadPoolExecutor(1,thread_name_prefix="engine") as primary,
              ThreadPoolExecutor(1,thread_name_prefix="league") as league,
              ThreadPoolExecutor(1,thread_name_prefix="control") as control):
            for line in source:
                try:
                    if len(line)>65536:
                        raise ValueError
                    request=json.loads(line)
                    if (not isinstance(request,dict) or request.get("jsonrpc")!="2.0"
                            or not isinstance(request.get("method"),str)
                            or not isinstance(request.get("params",{}),dict)
                            or type(request.get("id")) is not int):
                        raise ValueError
                except ValueError:
                    send(dict(id=None,error=dict(code=-32600,message="Invalid request")))
                    continue
                method=request["method"]
                if method=="shutdown":
                    send(dict(id=request["id"],result=dict(stopping=True)))
                    break
                if method in ("manual","work") and not service.watchdog.stop.is_set():
                    # Prime before blocking on the next pipe read, even if
                    # the game was running when this process first started.
                    pipeline=service.pipeline()
                    if pipeline.pool is None:
                        LOG.info("solver workers ready %s",pipeline.prime())
                lane=(primary if method in ("work","clips","index","manual") else
                      league if method in ("sync","matchday","scan","vpg","cloud_sync") else control)
                lane.submit(respond,request)
            service.watchdog.close()
    finally:
        service.close()


def private_stdio():
    """Reserve the transport for this process before starting any helper.

    On Windows even a subprocess with captured output can inherit a live
    stdin. A process-list probe consumed the first message before serve()
    could read it. Put non-inheritable duplicates aside for the protocol
    and give both Python and native children harmless standard handles.
    """
    incoming=sys.stdin.fileno()
    outgoing=sys.stdout.fileno()
    sys.stdout.flush()
    source=os.fdopen(os.dup(incoming),"r",encoding="utf-8")
    sink=os.fdopen(os.dup(outgoing),"w",encoding="utf-8",newline="\n",buffering=1)
    with open(os.devnull,"rb") as null:
        os.dup2(null.fileno(),incoming)
    os.dup2(sys.stderr.fileno(),outgoing)
    if os.name=="nt":
        import ctypes
        import msvcrt
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        change=kernel.SetStdHandle
        change.argtypes=(ctypes.c_ulong,ctypes.c_void_p)
        change.restype=ctypes.c_int
        for key,fd in ((-10,incoming),(-11,outgoing)):
            if not change(key,msvcrt.get_osfhandle(fd)):
                raise ctypes.WinError(ctypes.get_last_error())
    sys.stdout=sys.stderr
    return source,sink


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",required=True,type=Path)
    args=parser.parse_args()
    db=args.db.resolve(strict=True)
    logs=db.parent/"logs"
    logs.mkdir(exist_ok=True)
    source,sink=private_stdio()
    log=RotatingFileHandler(logs/"worker.log",maxBytes=1_000_000,backupCount=3,encoding="utf-8")
    # httpx INFO messages contain the entire request URL, including signed
    # playback parameters. Keep those out of the persistent worker log.
    for channel in ("httpx","httpcore"):
        logging.getLogger(channel).setLevel(logging.WARNING)
    logging.basicConfig(level=logging.INFO,handlers=[log],format="%(asctime)s %(levelname)s %(message)s")
    # On Windows, loading the threaded BLAS DLL for the first time on an
    # inference thread after NVDEC initialization can stall the loader.
    # Initialize the numerical runtime on the main thread. The two solver
    # processes do their own work, each with a single BLAS thread.
    for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS"):
        os.environ[key]="1"
    import scipy.linalg
    LOG.info("start runtime=%s",__version__)
    if os.environ.get("SIEGE_TRACE_WORKER")=="1":
        import faulthandler
        faulthandler.enable()
        faulthandler.dump_traceback_later(20,repeat=True)
    with source,sink:
        serve(db,source,sink)


if __name__=="__main__":
    multiprocessing.freeze_support()
    main()
