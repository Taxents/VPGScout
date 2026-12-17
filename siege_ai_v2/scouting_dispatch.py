"""One automatic path from a scheduled Clubs fixture to the player directory.

A queue lease protects the match, a separate lock protects each recording.
Failed views carry their own retry clock. Never let a weak alternative
displace an accepted report, or a stale worker mark a changed match done.
"""
from collections import Counter
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import shutil
import sqlite3
import time
from types import SimpleNamespace
from urllib.error import HTTPError

from . import auto_queue as q, queue_lease, scheduling, scouting_discovery as discovery
from . import scouting_intake as intake, scouting_sources as sources, scouting_gate
from .hls_streamer import SubOnlyVodError
from .scouting_name_scan import guard
from .scouting_report_cache import reported_revision


def install(c):
    c.execute("""CREATE TABLE IF NOT EXISTS scouting_source_checks(
        match_id INTEGER NOT NULL, vod TEXT NOT NULL, signature TEXT NOT NULL,
        result TEXT NOT NULL, reason TEXT NOT NULL, attempts INTEGER NOT NULL,
        updated TEXT NOT NULL, due TEXT NOT NULL, PRIMARY KEY(match_id,vod))""")
    c.execute("""CREATE TABLE IF NOT EXISTS scouting_exclusions(
        match_id INTEGER PRIMARY KEY, reason TEXT NOT NULL, updated TEXT NOT NULL)""")


def excluded(c, mid):
    return c.execute("SELECT 1 FROM scouting_exclusions WHERE match_id=?", (mid,)).fetchone() is not None


def signature(c, mid, forms):
    # A corrected score, lineup or new HUD alias should permit another check
    # immediately. Role samples and player ratings are not source selectors.
    row = c.execute("""SELECT status,is_forfeit,kickoff_utc,home_team,away_team,
                    home_score,away_score FROM fixtures WHERE match_id=?""", (mid,)).fetchone()
    info = [tuple(row) if row else None, [tuple(r) for r in discovery.lineup(c, [mid])],
            list(map(sorted, forms)), intake.solver_version()]
    return sha256(json.dumps(info, ensure_ascii=False).encode()).hexdigest()


def due(c, mid, vod, key):
    return c.execute("""SELECT 1 FROM scouting_source_checks WHERE match_id=? AND vod=?
        AND signature=? AND result!='accepted' AND julianday(due)>julianday('now')""",
                     (mid, vod, key)).fetchone() is None


def record(c, mid, vod, key, result, reason, hours):
    now = q._now_utc()
    with c:
        c.execute("""INSERT INTO scouting_source_checks VALUES(?,?,?,?,?,1,?,?)
            ON CONFLICT(match_id,vod) DO UPDATE SET signature=excluded.signature,
            result=excluded.result,reason=excluded.reason,
            attempts=CASE WHEN signature=excluded.signature THEN attempts+1 ELSE 1 END,
            updated=excluded.updated,due=excluded.due""",
                  (mid, vod, key, result, reason, q._iso(now), q._iso(now+timedelta(hours=hours))))
        if result == "restricted":
            c.execute("""INSERT INTO vod_restricted(vod_id,until_utc) VALUES(?,?)
                ON CONFLICT(vod_id) DO UPDATE SET until_utc=excluded.until_utc
                WHERE julianday(until_utc)<julianday(excluded.until_utc)""",
                      (vod, q._iso(now+timedelta(hours=hours))))


def verified_folder(db, mid):
    """Use a fully published revision exclusively, even with other saved viewpoints."""
    revision = reported_revision(db, mid)
    if not revision:
        return
    root = db.parent
    paths = [root/"scouting-reconstructions"/str(mid)/revision,
             root/"scouting-imports"/"revisions"/revision]
    paths.extend((root/"scouting-intake").glob("*/"+revision))
    from .scouting_refresh import digest
    for target in paths:
        if (target/"timeline.json").is_file() and digest(target/"timeline.json") == revision:
            return target
    raise scouting_gate.Withheld("Missing registered replay. Preserved the current report")


def _asymmetric_lineup_ok(c, mid):
    """Allow completed non-forfeit matches where at least one side has >=8 unique players (total >=11)."""
    frow = c.execute(
        "SELECT home_team, away_team FROM fixtures WHERE match_id=? AND status='complete' AND is_forfeit=0",
        (mid,),
    ).fetchone()
    if not frow:
        return False
    rows = c.execute(
        "SELECT vpg_user_id, team_name FROM player_matches WHERE match_id=? AND is_forfeit=0",
        (mid,),
    ).fetchall()
    uids = [r[0] for r in rows if r[0] and r[0] > 0]
    if len(uids) != len(rows) or len(set(uids)) != len(rows):
        return False
    hc = sum(1 for _, t in rows if t == frow[0])
    ac = sum(1 for _, t in rows if t == frow[1])
    return max(hc, ac) >= 8 and max(hc, ac) <= 11 and (hc + ac) >= 11


def obtain(c, mid, progress):
    """Resolve the actual lineup before any video request, including a manual retry."""
    progress(3, "Checking registered participants")
    if mid not in discovery.eligible(c, [mid]) and not _asymmetric_lineup_ok(c, mid):
        ko_row = c.execute("SELECT kickoff_utc FROM fixtures WHERE match_id=?", (mid,)).fetchone()
        ko_dt = q._parse_iso(ko_row[0]) if ko_row and ko_row[0] else None
        if ko_dt is not None and (q._now_utc() - ko_dt) > timedelta(hours=24):
            raise sources.SourceRequired("No complete lineup (>24h old)")
        if q.fixtures.needs_lineup(c, mid, q._now_utc()):
            q.fixtures.hydrate(c, mid, lambda path: q.vpg_get(path, conn=c), job=getattr(progress, "job", None))
        if mid not in discovery.eligible(c, [mid]) and not _asymmetric_lineup_ok(c, mid):
            raise sources.SourceRequired("Waiting for a complete, unique lineup")
    row = c.execute("""SELECT home_team,home_slug,away_team,away_slug FROM fixtures
                         WHERE match_id=?""", (mid,)).fetchone()
    progress(4, "Checking linked clubs and participant channels")
    # The existing graph caches official club endpoints and respects cooldowns.
    # A name-only entry or a reserve still cannot satisfy the source query.
    q.gather_linked_twitch_channels(c, mid, *row, enrich_api_limit=0)
    state = discovery.discover(c, [mid], progress, accounts=8, archives=12)
    if state["catalogue"].get("limited"):
        raise RuntimeError("TWITCH_RATE_LIMIT")
    return state


def refresh_existing(db, target, progress):
    """Reuse the accepted reconstruction, recovering a lost activation on restart."""
    from .scouting_pipeline import pipeline
    from .scouting_blind import NoWindows
    from .recovery_engine import activate
    progress(82, "Checking the existing player profiles")
    state = "complete"
    try:
        pipeline(db, [target], progress, offline=True, expected_revision=target.name)
    except NoWindows:
        state = "no assessment"
    progress()
    if target.parent.parent.name in ("scouting-intake", "scouting-reconstructions"):
        activate(target.parent, target)
    data = json.loads((target/"timeline.json").read_bytes())
    return dict(status=state, vod=data["vod"], start=data["start"], revision=target.name, existing=True)


class SecondPass:
    """Keep a validated source window for use after distinct views have run."""
    def __init__(self,window):
        self.window=window


def attempt(db, mid, view, progress, *, window=None):
    """Resolve one view, then run the same intake and automatic guard as the desktop."""
    progress(8, "Matching both clubs and the advancing clock")
    vod, start, duration, tags = window or sources.resolve(db, mid, vod=view["vod"])
    if vod!=view["vod"]:
        raise ValueError("A checked range must match its source")
    # On a v3 runtime, reject a persistent goal-line view before the expensive
    # pass. Inconclusive probes leave the normal capture checks in charge.
    if window is None and not reported_revision(db, mid):
        try:
            from siege_engine.vision.camera import public
            screen = public(vod, start, duration=duration, pulse=progress)
        except InterruptedError:
            raise
        except (ImportError, OSError, ValueError):
            screen = None
        if screen is not None and screen.state == "unsupported":
            raise scouting_gate.Withheld("Goalkeeper camera obscures the field")
    spec = intake.register(db, mid, vod, start, duration, tags)
    args = SimpleNamespace(db=db, reports=True, reconstruct=False, camera=False)
    state = intake.execute(args, spec, progress=progress, admit=scouting_gate.inspect)
    result = verified_folder(db, mid)
    if not result or result.parent != intake.location(db, spec):
        raise ValueError("unpublished report")
    return dict(status=state, vod=vod, start=start, revision=result.name, login=view["login"])


def notice(percent=None, message=None):
    guard()
    if message:
        print(message, flush=True)


def process_views(db, c, mid, progress=notice, *, explicit=False, views=None, processor=None,
                  second_pass=None):
    """A verified candidate is final. A rejected one is local to that view."""
    progress()
    if excluded(c, mid):
        raise scouting_gate.Withheld("Fixture excluded from automatic analysis")
    if target := verified_folder(db, mid):
        return refresh_existing(db, target, progress)
    if shutil.disk_usage(db.parent).free < 5*1024**3:
        raise OSError("Low disk space")
    if views is None:
        views = discovery.ranked_views(db, mid)
    if not views:
        raise sources.SourceRequired("No linked public recording yet")
    base = signature(c, mid, sources.fixture_tags(db, mid))
    tried = set()
    outcomes = Counter()
    summary = []
    # Distinct camera views are the cheapest independent evidence. Avoid
    # running the expensive compatibility tracker before trying them, but
    # keep that route available for every inconclusive screened recording.
    deferred=[]
    for view,retry in chain(((v,None) for v in views),deferred):
        vod = view["vod"]
        if retry is None and vod in tried:
            continue
        tried.add(vod)
        # A growing archive may cover only the opening when first discovered.
        # Its previous failed probe becomes stale once more of this fixture is public.
        key = base
        if "length" in view and "estimate" in view:
            coverage = min(1800,max(0,int(view["length"])-int(view["estimate"])))
            if coverage < 1800:
                key = sha256(f"{base}/{coverage//60}".encode()).hexdigest()
        if not explicit and not due(c, mid, vod, key):
            outcomes["cooldown"] += 1
            continue
        progress(7, f"Checking recording {len(tried)} of {len(views)}" if retry is None
                 else "Checking an uncertain source with the established tracker")
        try:
            if retry is None:
                result = (processor or attempt)(db, mid, view, progress)
                if isinstance(result,SecondPass):
                    if second_pass is None:
                        raise RuntimeError("No second pass available")
                    deferred.append((view,result.window))
                    continue
            else:
                result=second_pass(db,mid,view,progress,retry)
        except InterruptedError:
            raise
        except (SubOnlyVodError, sources.NotPublic):
            label, reason, pause = "restricted", "Private or unavailable recording", 24
        except HTTPError as exc:
            code = exc.code
            exc.close()
            if code == 429:
                raise RuntimeError("TWITCH_RATE_LIMIT") from exc
            if code in (401, 403, 404, 410):
                label, reason, pause = "restricted", "Recording unavailable", 24
            else:
                label, reason, pause = "network", "Playback interrupted", .5
        except (sources.TagsRequired, sources.SourceRequired):
            label, reason, pause = "unmatched", "No unique advancing scoreboard", 12
        except scouting_gate.Withheld as exc:
            label, reason, pause = "withheld", str(exc), 24
        except ValueError as exc:
            # Only source-specific errors are eligible for automatic fallback.
            # A broken local report must stop and be recovered on the same view.
            if reported_revision(db, mid):
                raise
            if str(exc) not in SOURCE_ERRORS:
                raise
            label, reason, pause = "withheld", SOURCE_ERRORS[str(exc)], 24
        except OSError:
            if reported_revision(db, mid):
                raise
            label, reason, pause = "network", "Incomplete public stream", .5
        else:
            progress()
            record(c, mid, vod, key, "accepted", "Full match report built", 0)
            return result
        progress()
        record(c, mid, vod, key, label, reason, pause)
        summary.append(reason)
        outcomes[label] += 1
    if outcomes["network"]:
        raise OSError("Incomplete public stream")
    if outcomes["withheld"]:
        raise scouting_gate.Withheld(next((s for s in summary if s not in
            ("Private or unavailable recording", "Recording unavailable", "No unique advancing scoreboard")),
            "No recording passed the quality checks"))
    if outcomes["unmatched"]:
        raise sources.TagsRequired("No matching scoreboard on the linked recordings")
    if outcomes["restricted"]:
        raise sources.NotPublic("No public recording available")
    raise sources.SourceRequired("No new recording is ready for another check")


SOURCE_ERRORS = {
    "Camera or kit calibration ambiguous": "Could not align this camera with both teams",
    "insufficient two-sided radar evidence": "Both teams are not visible clearly enough",
    "insufficient two-sided HUD": "Insufficient radar support",
    "insufficient white opponent evidence": "Too few opponent markers",
    "unsupported radar layout": "Unrecognised radar palette",
    "wrong clubs, incomplete clock or interrupted broadcast": "Unverified clubs or clock",
    "Incomplete scoreboard": "Incomplete scoreboard",
    "Invalid scoreboard transition": "Inconsistent scoreboard transitions",
    "Final score mismatch": "Final score disagrees with fixture",
    "unstable motion": "Discontinuous tracking",
}


def request(db, mid):
    """One-click history requests use the same discovery and alternate-view path."""
    guard()
    with closing(sqlite3.connect(db, timeout=10)) as c:
        q.ensure_auto_queue_schema(c)
        install(c)
        c.commit()
        if excluded(c, mid):
            raise scouting_gate.Withheld("Fixture excluded")
        if not verified_folder(db, mid):
            obtain(c, mid, notice)
        return process_views(db, c, mid, explicit=True)["status"]


class Progress:
    """Heartbeat outside video work. Renew the lease only for the same inputs."""
    def __init__(self, c, job, throttle):
        self.c, self.job = c, job
        self.last = self.service = time.monotonic()
        self.idle = {"eco": .32, "balanced": .05, "full": 0.}[throttle]

    def __call__(self, percent=None, message=None):
        guard()
        now = time.monotonic()
        if percent is None and now-self.last < 2:
            return
        if message:
            print(self.job.mid, message, flush=True)
        with self.c:
            self.c.execute("BEGIN IMMEDIATE")
            self.job.verify(self.c)
            self.job.check_inputs(self.c)
            if excluded(self.c, self.job.mid):
                raise queue_lease.LostLease("Excluded while processing")
            if percent is not None or now-self.service >= 30:
                fields = dict(progress_pct=percent, stage_msg=message) if percent is not None else {}
                self.job.write(self.c, **fields)
                self.service = now
        # The detector needs a fixed sampling rate for its temporal context.
        # Throttle wall time at checkpoints instead of dropping observations.
        if self.idle and percent is None:
            time.sleep(min(2., self.idle*(now-self.last)))
        self.last = time.monotonic()


def recover(c, lock_id):
    """The sidecar lock distinguishes a restart from another active worker."""
    q.ensure_auto_queue_schema(c)
    install(c)
    c.commit()
    with c:
        c.execute("BEGIN IMMEDIATE")
        queue_lease.recover_interrupted(c, lock_id)
        c.execute("""UPDATE vod_processing_queue SET status='QUEUED',progress_pct=0,
            stage_msg='Recovered after app restart'
            WHERE status='PROCESSING' AND (julianday(updated_utc)<julianday('now','-45 minutes')
               OR match_id IN (SELECT match_id FROM vod_job_leases
                              WHERE julianday(expires_utc)<=julianday('now')))""")
        c.execute("""UPDATE vod_processing_queue SET status='SKIPPED_DEFAULT',progress_pct=0,
                      stage_msg='Excluded from automatic scouting'
                  WHERE status IN ('QUEUED','WAITING_VOD')
                    AND match_id IN (SELECT match_id FROM scouting_exclusions)""")


def linked_ready(c):
    ids = [r[0] for r in c.execute("""SELECT match_id FROM vod_processing_queue
        WHERE status IN ('QUEUED','WAITING_VOD') AND (coalesce(next_retry_utc,'')=''
            OR julianday(next_retry_utc)<=julianday('now'))""")]
    # Use one set-based query. Never run one catalogue query per queued match.
    return sorted({row[0] for row in c.execute(discovery.SQL, (json.dumps(ids),)) if row[3]})


def finish(c, job, result):
    if result.get("status") == "review":
        reason = result.get("reason") or "Saved for review"
        with c:
            c.execute("BEGIN IMMEDIATE")
            job.verify(c)
            job.write(c, status="REVIEW", progress_pct=100, stage_msg=reason,
                      error_msg="", next_retry_utc="", stream_mode="scouting",
                      vod_id=str(result.get("vod") or ""),
                      seek_offset_s=int(result.get("start") or 0))
        return dict(status="REVIEW", match_id=job.mid, reason=reason)
    with c:
        c.execute("BEGIN IMMEDIATE")
        job.verify(c)
        job.check_inputs(c)
        fields = dict(status="DONE", progress_pct=100, stage_msg="Player reports and search updated",
                      error_msg="", next_retry_utc="", stream_mode="scouting",
                      vod_id=str(result["vod"]), vod_url="https://www.twitch.tv/videos/"+str(result["vod"]),
                      seek_offset_s=int(result["start"]))
        if result.get("login"):
            fields["twitch_channel"] = result["login"]
        job.write(c, **fields)
    return dict(status="DONE", match_id=job.mid, revision=result["revision"], existing=result.get("existing", False))


def reschedule(c, job, attempts, ko, reason, *, short=False):
    kickoff = q._parse_iso(ko)
    now = q._now_utc()
    if reason == "No complete lineup (>24h old)" or (
        reason == "Waiting for a complete, unique lineup" and kickoff and (now - kickoff) > timedelta(hours=24)
    ):
        state = "NO_VOD"
        job.update(c, status=state, stage_msg="Skipped: no complete lineup (>24h old)",
                   error_msg=reason, progress_pct=0, next_retry_utc="")
        return dict(status=state, match_id=job.mid, reason=reason)
    if reason == "No linked public recording yet" and kickoff and (now - kickoff) > timedelta(hours=48):
        state = "NO_VOD"
        job.update(c, status=state, stage_msg="Skipped: no public VOD (>48h old)",
                   error_msg=reason, progress_pct=0, next_retry_utc="")
        return dict(status=state, match_id=job.mid, reason=reason)
    recent = kickoff and now-timedelta(hours=4) <= kickoff <= now
    if recent and not short and reason in (
            "Waiting for a complete, unique lineup", "No linked public recording yet",
            "No new recording is ready for another check", "No matching scoreboard on the linked recordings"):
        # A first publication can take a few minutes. Preserve the normal
        # retry budget for later in the day and respect each view's cooldown.
        state = "WAITING_VOD"
        delay = 5 if now-kickoff < timedelta(minutes=90) else 12
        job.update(c,status=state,stage_msg=f"Retry in {delay}m ({reason})",error_msg="",progress_pct=0,
                   next_retry_utc=q._iso(now+timedelta(minutes=delay)))
    elif short:
        state = "WAITING_VOD"
        job.update(c, status=state, stage_msg=reason, error_msg="", progress_pct=0,
                   next_retry_utc=q._iso(q._now_utc()+timedelta(minutes=15)))
    else:
        state = q._schedule_backoff_or_stop(c, job.mid, attempts, ko, reason, job=job)
    return dict(status=state, match_id=job.mid, reason=reason)


def dispatch(c, db, runs, throttle, lock_id, *, processor=None,second_pass=None):
    recover(c, lock_id)
    prepared = linked_ready(c)
    with c:
        c.execute("BEGIN IMMEDIATE")
        row = scheduling.next_ready(c, linked=prepared)
        if not row:
            return {"status": "IDLE"}
        mid, _, _, _, _, _, _, ko, attempts, priority, prior = row
        requested = c.execute("SELECT stage_msg FROM vod_processing_queue WHERE match_id=?", (mid,)).fetchone()[0]
        job = queue_lease.Lease(mid, runs)
        job.claim(c, lock_id)
        job.write(c, stream_mode="scouting-pending")
    progress = Progress(c, job, throttle)
    try:
        if not verified_folder(db, mid):
            obtain(c, mid, progress)
        job.bind_inputs(c)
        options = {"processor":processor} if processor is not None else {}
        if second_pass is not None:
            options["second_pass"]=second_pass
        result = process_views(db, c, mid, progress, explicit=priority>=190 or requested=="Queued for manual retry", **options)
        return finish(c, job, result)
    except queue_lease.LostLease:
        raise
    except InterruptedError:
        playing = q.is_fc27_running()
        job.update(c, status=prior, progress_pct=0,
                   stage_msg="Paused for game" if playing else "Inputs changed. Checking again")
        return {"status": "PAUSED_GAMING" if playing else "CANCELLED", "match_id": mid}
    except (sources.SourceRequired, sources.NotPublic, sources.TagsRequired, scouting_gate.Withheld) as exc:
        return reschedule(c, job, attempts or 0, ko, str(exc))
    except (OSError, sqlite3.OperationalError) as exc:
        reason = "Low disk space" if str(exc) == "Low disk space" else "Interrupted. Reusing completed measurements"
        return reschedule(c, job, attempts or 0, ko, reason, short=True)
    except Exception as exc:
        if str(exc) == "TWITCH_RATE_LIMIT":
            return reschedule(c, job, attempts or 0, ko, "Public catalogue cooldown", short=True)
        # Keep signed playback URLs and provider credentials out of queue text,
        # but log the full traceback to the worker log so failures are never silent.
        import logging
        logging.getLogger("studio").exception("dispatch failed match_id=%s err=%s", mid, type(exc).__name__)
        job.update(c, status="FAILED", stage_msg="Scouting could not finish", error_msg=type(exc).__name__)
        return dict(status="FAILED", match_id=mid, reason=type(exc).__name__)


def process_next(db, runs, throttle="balanced"):
    if q.is_fc27_running():
        return {"status": "PAUSED_GAMING"}
    if not Path(db).is_file():
        raise FileNotFoundError("missing scouting database")
    with queue_lease.worker_lock(db) as lock_id:
        if not lock_id:
            return {"status": "IDLE", "reason": "Another worker is already active"}
        with closing(sqlite3.connect(db, timeout=20)) as c:
            try:
                return dispatch(c, Path(db), Path(runs), throttle, lock_id)
            except queue_lease.LostLease:
                return {"status": "CANCELLED"}
