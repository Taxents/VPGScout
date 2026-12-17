"""Play a mixed queue against a newly migrated, isolated copy of the development library.

Results use actual elapsed time. Failed and rejected work stays in the queue
denominator. Only successful publication counts toward scouting throughput.
"""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import threading
import time
import gc
import sys
import psutil

from .benchmark_sources import DB,LAB,ROOT
from .release import duplicate
from .store import canonical,connect,context,install,write
from . import jobs


def cases(manifest,mode):
    log=LAB/manifest/"sources.jsonl"
    if log.parent.resolve().parent!=LAB:
        raise ValueError("Expected private discovery results")
    rows=[json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    if any(row["mid"]==1658021 for row in rows):
        raise ValueError("Excluded match in cohort")
    requests=[]
    def window(row):
        spec={k:row[k] for k in ("mid","vod","start","duration","tags")}
        return "screened" if row["known"] else "discovered",spec
    valid=[r for r in rows if r["state"]=="located"]
    first={r["mid"]:r for r in valid}
    for mid in (1656115,1658000,1664573):
        if mid in first:
            requests.append(window(first[mid]))
    local=ROOT/"ACG-DP video clips"
    if mode=="halves":
        return [("local_pair",dict(mid=1653934,path=str((local/"01-first-half.mp4").resolve(strict=True)),
                    second_path=str((local/"02-second-half.mp4").resolve(strict=True)),tags=["ACG","DP"]))]
    for path in ("01-first-half.mp4","02-second-half.mp4"):
        requests.append(("local_half",dict(mid=1653934,path=str((local/path).resolve(strict=True)),
                                           tags=["ACG","DP"])))
    failed=next((r for r in rows if r["state"] in ("OSError","NotPublic")),None)
    if failed:
        requests.append(("unavailable",dict(mid=failed["mid"],vod=failed["vod"])))
    if mode=="pilot":
        return requests[:2]+requests[3:4]+requests[5:]
    if mode=="recovery":
        # The interruption trial also lost two downloads on an otherwise
        # accessible broadcast. Retry those exact public ranges with the
        # end-on view, a known extraction and the original negative control.
        return [window(first[mid]) for mid in (1656115,1658000,1664631,1656068)]+requests[5:]
    # A previous dispatch attempt completed with a score that disagreed
    # with VPG. Its process status alone must never validate this window.
    requests.append(("score_check",dict(mid=1654180,vod="2953139369",start=4187,duration=1020)))
    selected=[r for r in valid if r["mid"] not in (1656115,1658000,1664573)]
    requests.extend(map(window,selected))
    if mode=="unseen":
        requests=[r for r in requests if r[0]=="discovered"]
    if mode=="design":
        requests=[r for r in requests if r[0]=="screened" and r[1]["mid"]!=1656115]
    if mode=="mixed" and not 25<=len({r["vod"] for r in valid})<=70:
        raise ValueError("Expected a complete mixed deck")
    return requests


def disk(root):
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


class Resources:
    """Sample the coordinator and solver workers, including child processes."""
    def __init__(self):
        self.peak=0
        self.peak_child=0
        self.samples=0
        self.failures=Counter()
        self.done=threading.Event()
        self.reader=threading.Thread(target=self.sample,daemon=True,name="trial-stats")
        self.reader.start()
        self.previous=sys.unraisablehook
        self.observer=self._record
        sys.unraisablehook=self.observer

    def _record(self,details):
        # A failing ctypes destructor can leave Python running and return
        # a zero process status. Keep no exception, URL or traceback alive.
        self.failures[details.exc_type.__name__]+=1
        self.previous(details)

    def sample(self):
        owner=psutil.Process()
        while not self.done.is_set():
            try:
                children=sum(p.memory_info().rss for p in owner.children(recursive=True))
                self.peak=max(self.peak,owner.memory_info().rss+children)
                self.peak_child=max(self.peak_child,children)
                self.samples+=1
            except psutil.Error:
                pass
            self.done.wait(.5)

    def finish(self):
        try:
            gc.collect()
        finally:
            if sys.unraisablehook is self.observer:
                sys.unraisablehook=self.previous
            self.done.set()
            self.reader.join(timeout=3)
        return dict(samples=self.samples,process_tree_peak_rss_bytes=self.peak,
                    children_peak_rss_bytes=self.peak_child,cleanup_errors=dict(self.failures))


def keep_inputs(pipeline,parent,executor,base=0):
    """Opt-in numerical cache for independent solver experiments. No video."""
    folder=parent/"measurements"
    folder.mkdir(exist_ok=True)
    capture=pipeline._capture
    files=[]
    def measured(c,job,source,progress):
        ctx,obs=capture(c,job,source,progress)
        if files:
            files[-1].result()
        path=folder/f"{job.mid}-{job.id}-{base+len(files)}.npz"
        def persist():
            obs.save(path)
            return dict(name=path.name,sha256=sha256(path.read_bytes()).hexdigest(),
                        mid=job.mid,job=job.id,media=source.sha,roster=ctx['sha'])
        files.append(executor.submit(persist))
        return ctx,obs
    pipeline._capture=measured
    return files


def corpus_recorder(parent):
    """Private development only. No local recording, account names or URLs."""
    from .vision.ocr_corpus import Capture
    import secrets
    root=parent/"ocr"
    root.mkdir(exist_ok=True)
    if root.resolve().parent!=parent.resolve():
        raise ValueError("Unexpected corpus location")
    def create(job,source,ctx):
        if job.spec["source_type"]!="twitch_vod":
            return None
        if (job.mid==1658021 or job.mid!=ctx["mid"] or not str(source.key).isdecimal()
                or not 6<=len(str(source.key))<=16 or source.key!=job.spec["vod"]
                or ctx["sha"]!=job.spec["roster_sha"]):
            raise ValueError("Unbound development exposure")
        # A restarted job must never replace a prior shard or its receipt.
        folder=root/f"{job.mid}-{job.id}-{secrets.token_hex(5)}"
        return Capture(folder,mid=job.mid,vod=source.key,start_us=source.offset_us,
                       source_sha=source.sha,roster_sha=ctx["sha"])
    return create


def validate(c,root,before):
    from siege_ai_v2.preservation import protected
    from .tracking.timeline import Timeline
    if protected(c)!=before:
        raise AssertionError("Protected library changed during video processing")
    if c.execute("PRAGMA quick_check").fetchall()!=[("ok",)] or c.execute("PRAGMA foreign_key_check").fetchall():
        raise AssertionError("Database check failed")
    if c.execute("""SELECT 1 FROM studio_video_jobs WHERE token IS NOT NULL OR expires_utc IS NOT NULL
                    OR state IN ('PROCESSING','QUEUED') LIMIT 1""").fetchone():
        raise AssertionError("Queue or lease remained active")
    if list((root/"temp").glob("studio-vod-*")):
        raise AssertionError("Unreleased temporary VOD")
    if c.execute("""SELECT 1 FROM video_active JOIN match_video_runs USING(match_id,revision_sha)
                    WHERE match_id IN (1656115,1656091,1654180,1658021) OR
                    (match_id=1653934 AND (source_type!='local_file'
                        OR source_key!='pair:'||source_revision
                        OR coalesce(json_array_length(evidence_json,'$.diagnostics.local_parts'),0)!=2))""").fetchone():
        raise AssertionError("A negative control was published")
    stats=[]
    for mid,relative,digest,live,full,direct in c.execute("""SELECT match_id,timeline_path,
                    timeline_sha,live_ticks,supported_ticks,direct_ticks FROM match_video_runs"""):
        p=(root/relative).resolve(strict=True)
        if not p.is_relative_to(root.resolve()):
            raise ValueError("Unexpected timeline location")
        timeline=Timeline.load(p,digest)
        q=timeline.summary()
        if (q["match_id"],q["live"],q["supported"],q["direct"])!=(mid,live,full,direct):
            raise AssertionError("Stored timeline disagrees with run")
        if q["player_jumps"] or q["ball_jumps"]:
            raise AssertionError("Motion violation")
        stats.append(p.stat().st_size)
    return dict(timelines=len(stats),largest_bytes=max(stats,default=0),
                published=c.execute("SELECT count(*) FROM video_active").fetchone()[0],
                credits=c.execute("SELECT count(*) FROM active_video_credits").fetchone()[0])


def summary(rows,elapsed):
    import numpy as np
    ok=[r for r in rows if r["state"]=="PUBLISHED"]
    dense=[r for r in rows if "quality" in r]
    return dict(states=dict(Counter(r["state"] for r in rows)),jobs=len(rows),
                recording_ids=len(set(r["recording"] for r in rows))+sum(r["cohort"]=="local_pair" for r in rows),
                analysed=len(dense),
                wall_s=round(elapsed,3),per_job_s=round(elapsed/len(rows),3) if rows else None,
                per_published_s=round(elapsed/len(ok),3) if ok else None,
                job_latency_p50_p95_s=np.round(np.percentile([r["seconds"] for r in rows],[50,95]),3).tolist()
                if rows else None,
                totals={key:sum(r["quality"][key] for r in dense)
                        for key in ("live","supported","direct","interruptions","player_jumps","ball_jumps")})


def paused_state(c,root):
    if c.execute("SELECT 1 FROM studio_video_jobs WHERE token IS NOT NULL OR expires_utc IS NOT NULL OR state='PROCESSING'").fetchone():
        raise AssertionError("A suspended job retained its lease")
    if list((root/"temp").glob("studio-vod-*")):
        raise AssertionError("A suspended capture retained its media")


def resume_inputs(c,root,requested,previous):
    """Only reopen an interrupted, private trial, never an arbitrary queue."""
    from .store import digest
    paused_state(c,root)
    if len(previous)!=len({r["id"] for r in previous}):
        raise ValueError("Duplicate completion")
    completed={r["id"]:r["state"] for r in previous}
    work=c.execute("""SELECT id,match_id,source_key,spec_json,state FROM studio_video_jobs ORDER BY id""").fetchall()
    if not work or len(work)!=len(requested) or len(previous)>=len(work):
        raise ValueError("Expected an incomplete trial with the original manifest")
    index={}
    for (uid,mid,sha,encoded,state),(kind,request) in zip(work,requested,strict=True):
        spec=json.loads(encoded)
        if (state!=completed.get(uid,"QUEUED") or digest(spec)!=sha or mid!=request["mid"] or
                any((spec.get("second",{}).get("path") if k=="second_path" else spec.get(k))!=v
                    for k,v in request.items()) or
                spec["roster_sha"]!=context(c,mid)["sha"]):
            raise ValueError("The queued source or fixture has changed")
        index[uid]=(kind,spec.get("vod") or Path(spec["path"]).name)
    if not completed.keys()<=index.keys():
        raise ValueError("Missing completion")
    return index


def await_guard(test,enabled):
    if not test():
        return 0.
    if not enabled:
        raise InterruptedError("Paused for FC 27 or missing process visibility")
    then=time.monotonic()
    print("Paused for gameplay. All recording and accelerator work released.",flush=True)
    while test():
        time.sleep(2.)
    delay=time.monotonic()-then
    print("Gameplay ended. Resuming the same private queue.",round(delay,2),flush=True)
    return delay


def run(name,mode,manifest,simulate,cache=False,resume=False,wait_guard=False,ocr_corpus=False,
        extra_views=False):
    from siege_ai_v2.hls_streamer import is_fc27_running
    from siege_ai_v2.preservation import protected
    from .daemon import Service
    from .tracking.revision import algorithm
    from .scouting.run import ALGORITHM
    if extra_views and (ocr_corpus or not cache):
        raise ValueError("Extra views require the pinned profile and a numerical cache")
    parent=LAB/name
    if parent.resolve().parent!=LAB or (parent/"result.json").exists():
        raise ValueError("Expected a new private destination")
    startup_wait=await_guard(is_fc27_running,wait_guard)
    parent.mkdir(exist_ok=resume)
    root=parent/"data"
    db=root/"vpg_intelligence.sqlite"
    if resume:
        if (not db.is_file() or db.resolve()!=db or not (parent/"jobs.jsonl").is_file()
                or not (parent/"progress.json").is_file()):
            raise ValueError("Missing trial files")
    else:
        duplicate(DB,db)
    requested=cases(manifest,mode)
    fake=threading.Event()
    events=json.loads((parent/"progress.json").read_bytes()) if resume else []
    prior_t=max((v["at"] for v in events),default=0.)
    results=([json.loads(s) for s in (parent/"jobs.jsonl").read_text(encoding="utf-8").splitlines()]
             if resume else [])
    checkpoint=parent/"trial.json"
    prior=json.loads(checkpoint.read_bytes()) if resume and checkpoint.is_file() else {}
    prior_t=prior.get("wall_s",prior_t)
    previous_cache=parent/"measurements"/"inputs.json"
    saved=json.loads(previous_cache.read_bytes()) if resume and previous_cache.is_file() else []
    waits=[]
    pause={"requested":False,"verified":False}
    if prior:
        pause.update(prior["game"])
    elif resume and simulate and any(v["stage"]=="Reading match" and v["progress"]>=12 for v in events):
        # A previous trial has no signed interruption receipt. Exercise the
        # simulation again so its success can be verified in this process.
        pause["prior_interruption"]=True
    def game():
        # A simulated launch supplements the actual process guard.
        return is_fc27_running() or fake.is_set()
    def progress(update):
        events.append(dict(at=round(prior_t+time.monotonic()-started,3),**update))
        if (simulate and not pause["requested"] and update["stage"]=="Reading match"
                and 12<=update["progress"]<74):
            pause["requested"]=True
            fake.set()
            service.watchdog.poll()
    index={}
    with closing(connect(db)) as c:
        if not resume:
            install(c,db)
        if not resume and c.execute("SELECT count(*) FROM studio_video_jobs").fetchone()[0]:
            raise ValueError("The fixed input is no longer an empty queue")
        before=protected(c)
        if resume:
            index=resume_inputs(c,root,requested,results)
            if prior and (prior["protected"]!=before or prior["cache"]!=cache or prior["mode"]!=mode
                          or prior.get("ocr_corpus",False)!=ocr_corpus
                          or prior.get("extra_views",False)!=extra_views or prior["manifest"]!=manifest):
                raise ValueError("Trial settings or protected rows changed")
            if not prior:
                # The first interrupted pilot predates the durable receipt.
                # Support recovery only before the first full extraction.
                with closing(connect(DB,read_only=True)) as src:
                    original=protected(src)
                if (any(before.get(k)!=v for k,v in original.items()) or
                        any(v["rows"] for k,v in before.items() if k not in original) or
                        saved or c.execute("SELECT count(*) FROM match_video_runs").fetchone()[0] or
                        any(r["state"]!="REJECTED_CAMERA" for r in results)):
                    raise ValueError("Cannot verify unreceipted trial")
        for label,spec in ([] if resume else requested):
            job=jobs.submit(c,**spec)
            check=jobs.submit(c,**spec)
            if not check["existing"] or job["existing"] or check["id"]!=job["id"]:
                raise AssertionError("Unexpected duplicate claim")
            index[job["id"]]=(label,spec.get("vod") or Path(spec["path"]).name)
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    baseline=prior.get("baseline_bytes",disk(root))
    started=time.monotonic()
    service=Service(db,progress,game_test=game)
    writer=ThreadPoolExecutor(1,thread_name_prefix="measurements") if cache else None
    files=[]
    tracking=algorithm()
    resources=Resources()
    try:
        pipeline=service.pipeline()
        # The replay compares a fixed roster snapshot. Do not query
        # provider accounts or mutate that input during timed work.
        pipeline.roster=None
        pipeline.profile=True
        pipeline.extra_views=extra_views
        if ocr_corpus:
            pipeline.ocr_capture=corpus_recorder(parent)
        if cache:
            files=keep_inputs(pipeline,parent,writer,len(saved))
        pipeline.prime()
        print("ready",len(index),round(time.monotonic()-started,3),flush=True)
        with (parent/"jobs.jsonl").open("a" if resume else "x",encoding="utf-8") as log,closing(connect(db)) as c:
            while c.execute("SELECT 1 FROM studio_video_jobs WHERE state='QUEUED'").fetchone():
                # First process the known camera rejection by itself, so a
                # simulated interruption cannot hide an already finished job.
                limit=1 if (not results or simulate and not pause["verified"]) else 6
                result=service.work(c,dict(limit=limit))
                for row in result.get("items",[]):
                    row["cohort"],row["recording"]=index[row["id"]]
                    row["reported_at_s"]=round(prior_t+time.monotonic()-started,3)
                    results.append(row)
                    print(json.dumps(row),file=log,flush=True)
                    print(row["mid"],row["state"],row["seconds"],row["detail"][:95],flush=True)
                if result["status"].startswith("PAUSED"):
                    paused_state(c,root)
                    if fake.is_set():
                        if service.work(c,dict(limit=1))["status"]!="PAUSED_GAMING":
                            raise AssertionError("Worker accepted work during simulated play")
                        fake.clear()
                        pause["verified"]=True
                        print("game interruption released leases and source media",flush=True)
                    elif not service.watchdog.gaming and not is_fc27_running():
                        raise InterruptedError("Unexpected suspension")
                    waits.append(await_guard(is_fc27_running,wait_guard))
                    service.watchdog.poll()
                    continue
                if not result.get("items"):
                    raise RuntimeError("The queue made no progress")
    finally:
        try:
            service.close()
        finally:
            usage=resources.finish()
            (parent/"resources.json").write_text(json.dumps(usage),encoding="utf-8")
        (parent/"progress.json").write_text(json.dumps(events),encoding="utf-8")
        if writer:
            writer.shutdown(wait=True)
            (parent/"measurements"/"inputs.json").write_text(
                json.dumps(saved+[f.result() for f in files],indent=2),encoding="utf-8")
        elapsed=prior_t+time.monotonic()-started
        stamp=dict(wall_s=elapsed,game=pause,mode=mode,manifest=manifest,protected=before,
                   baseline_bytes=baseline,cache=cache,tracking=tracking,ocr_corpus=ocr_corpus,
                   extra_views=extra_views,
                   wait_s=prior.get("wait_s",0.)+sum(waits),resumed=resume,
                   initial_wait_s=startup_wait,partial=prior.get("partial",resume and not prior))
        checkpoint.write_text(json.dumps(stamp,indent=2),encoding="utf-8")
    if len(set(r["id"] for r in results))!=len(index) or len(results)!=len(index):
        raise AssertionError("The queue did not return exactly one outcome per input")
    if usage["cleanup_errors"]:
        raise AssertionError("An inference or resource finalizer failed. See resources.json")
    if mode=="halves" and (len(results)!=1 or results[0]["state"] not in ("PUBLISHED","REVIEW")
                           or "quality" not in results[0]):
        raise AssertionError("Paired analysis did not complete")
    if simulate and not pause["verified"]:
        raise AssertionError("No guarded interruption was exercised")
    with closing(connect(db)) as c:
        checks=validate(c,root,before)
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    result=dict(**summary(results,elapsed),checks=checks,game=pause,resources=usage,
                wait_s=stamp["wait_s"],processing_s=round(elapsed-stamp["wait_s"],3),
                resumed=resume,partial_prior_clock_and_storage=stamp["partial"],
                diagnostic_cache=cache,tracking_algorithm=tracking,events=ALGORITHM,ocr_corpus=ocr_corpus,
                extra_views=extra_views,storage_delta_bytes=disk(root)-baseline)
    (parent/"result.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(result,flush=True)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--name",required=True)
    cli.add_argument("--manifest",default="sources07a")
    cli.add_argument("--mode",choices=("pilot","mixed","unseen","halves","design","recovery"),default="mixed")
    cli.add_argument("--ocr-corpus",action="store_true",help="Save private time-bound public nameplate strips for development")
    cli.add_argument("--simulate",action="store_true")
    cli.add_argument("--cache",action="store_true",help="also retain numerical measurements outside the library")
    cli.add_argument("--extra-views",action="store_true",help="capture alternate HUD geometry and inter-tick contact feet for private sensor tests")
    cli.add_argument("--resume",action="store_true",help="continue an interrupted private trial")
    cli.add_argument("--wait-guard",action="store_true",help="stay idle during gameplay and resume automatically")
    run(**vars(cli.parse_args()))
