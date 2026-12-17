"""Rebuild one anonymous replay using authenticated sensor data already on disk."""
from __future__ import annotations

import logging
from pathlib import Path
import re
import time
import zipfile

from .media import retries

from .store import advance, context, digest, table, write
from .tracking.repair import RULE, measurements, reconstruct
from .tracking.timeline import Timeline, checksum

LOG = logging.getLogger("siege.worker")
KEY = re.compile("[0-9a-f]{64}")


def original(root, mid, rev):
    if not KEY.fullmatch(rev):
        raise ValueError("Invalid source revision")
    candidates = [root/"scouting-reconstructions"/str(mid)/rev]
    candidates.extend((root/"scouting-intake").glob("*/"+rev))
    for directory in candidates:
        target = directory / "timeline.json"
        if target.is_file() and target.resolve() == target and checksum(target) == rev:
            return directory
    raise FileNotFoundError("Original sensor bundle unavailable")


def lookup(c,mid,revision,base_sha):
    if not table(c,"video_replays"):
        return
    row=c.execute("""SELECT track_key,timeline_sha FROM video_replays WHERE match_id=?
        AND revision_sha=? AND base_sha=? AND state='ready'""",(mid,revision,base_sha)).fetchone()
    if row and all(isinstance(k,str) and KEY.fullmatch(k) for k in row):
        return f"timelines/{mid}/{row[0]}.npz",row[1]


def validate_pair(base, playback):
    """Check the persisted arrays too. Quantization must not introduce a jump."""
    import numpy as np
    from .tracking.timeline import AIR
    if (base.meta.get("match_id") != playback.meta.get("match_id")
            or base.meta["timebase"] != playback.meta["timebase"]
            or not np.array_equal(base.pts, playback.pts)
            or not np.array_equal(base.flags & (255-AIR), playback.flags & (255-AIR))
            or not np.array_equal(base.direct, playback.direct)):
        raise ValueError("Replay clock or measurement coverage changed")
    fixed = base.supported
    if (not np.array_equal(base.source[fixed], playback.source[fixed])
            or not np.array_equal(base.xy[fixed], playback.xy[fixed])
            or not np.array_equal(base.z[fixed[:,22]], playback.z[fixed[:,22]], equal_nan=True)
            or np.any((playback.disputes & base.disputes) != base.disputes)):
        raise ValueError("Replay changed an existing observation")
    added = playback.supported & ~fixed
    disputed = playback.disputes[:,None] & (1 << np.arange(23, dtype=np.uint32))
    if (added & (disputed == 0)).any():
        raise ValueError("A reconstruction cannot become individual evidence")
    old, new = base.summary(), playback.summary()
    for key in ("interruptions", "longest", "missing", "player_jumps", "ball_jumps"):
        if new[key] > old[key]:
            raise ValueError(f"Replay regression in {key}")
    return new


def next_replay(c,db,*,pulse,mid=None,force=False):
    """Call under the normal worker permit. Expensive work holds no SQLite writer."""
    if not table(c,"video_replays"):
        return
    start=time.monotonic()
    root=Path(db).resolve(strict=True).parent
    pulse()
    retries.install(c)
    row=c.execute("""SELECT a.match_id,a.revision_sha,r.timeline_path,r.timeline_sha,r.source_revision,r.roster_sha
        FROM video_active a JOIN match_video_runs r USING(match_id,revision_sha)
        LEFT JOIN video_replays p USING(match_id,revision_sha)
        WHERE json_extract(r.evidence_json,'$.diagnostics.origin')='archived'
          AND (p.recipe IS NULL OR p.recipe<>?1 OR p.base_sha<>r.timeline_sha OR p.state='unavailable' OR ?2)
          AND (?2 OR NOT EXISTS(SELECT 1 FROM studio_media_retries d
              WHERE d.kind='replay' AND d.item=?1||':'||a.revision_sha AND d.retry_utc>unixepoch()))
          AND (?3 IS NULL OR a.match_id=?3)
          ORDER BY p.recipe IS NULL DESC,r.played DESC,a.match_id LIMIT 1""",
        (RULE,bool(force),mid)).fetchone()
    if not row:
        return
    match,revision,relative,base_sha,source_rev,roster=row
    ticket=RULE+":"+revision
    try:
        if not KEY.fullmatch(revision) or relative!=f"timelines/{match}/{revision}.npz":
            raise ValueError("Unbound replay path")
        path=root/relative
        if path.resolve(strict=True)!=path or context(c,match)["sha"]!=roster:
            raise ValueError("Changed evidence")
        base=Timeline.load(path,base_sha)
    except (OSError,ValueError,KeyError,zipfile.BadZipFile) as err:
        with write(c):
            retries.defer(c,"replay",ticket,type(err).__name__,minimum=3600)
        return dict(mid=match,state="deferred",reason=type(err).__name__)
    before=base.summary()
    state="unavailable"
    reason=None
    stats=before
    key=file_sha=None
    try:
        folder=original(root,match,source_rev)
        obs,peaks=measurements(db,folder,base,pulse=pulse)
        pulse()
        track=reconstruct(base,obs,peaks,pulse=pulse)
        after=track.summary()
        if (after["supported"]>before["supported"] or after["players"]>before["players"]
                or after["ball"]>before["ball"]):
            key=digest([RULE,revision,base_sha,source_rev])
            target=path.parent/(key+".npz")
            if target.resolve()!=target:
                raise ValueError("Unsafe replay path")
            file_sha=track.save(target)
            saved=validate_pair(base, Timeline.load(target,file_sha))
            if (saved!=after or saved["player_jumps"] or saved["ball_jumps"]
                    or saved["direct"]!=before["direct"]):
                raise ValueError("Replay round-trip failed")
            stats=saved
            state="ready"
        else:
            state="unchanged"
    except InterruptedError:
        raise
    except (OSError,ValueError,KeyError,IndexError,zipfile.BadZipFile) as err:
        # Keep the existing playable timeline. Suppress automatic tight retry
        # loops when a user has archived the underlying sensor cache.
        key=file_sha=None
        reason=type(err).__name__
        LOG.warning("replay mid=%d unavailable error=%s",match,type(err).__name__)
    pulse()
    elapsed=round(time.monotonic()-start,3)
    with write(c):
        if (not c.execute("""SELECT 1 FROM video_active JOIN match_video_runs USING(match_id,revision_sha)
                WHERE match_id=? AND revision_sha=? AND timeline_sha=? AND source_revision=?""",
                (match,revision,base_sha,source_rev)).fetchone() or context(c,match)["sha"]!=roster):
            raise ValueError("Active report changed while reconstructing")
        previous=lookup(c,match,revision,base_sha)
        if reason or (previous and state!="ready"):
            retries.defer(c,"replay",ticket,reason or "Retained",minimum=3600)
        else:
            retries.clear(c,"replay",ticket)
        if previous and state!="ready":
            return dict(mid=match,state="retained",elapsed=elapsed)
        c.execute("""INSERT INTO video_replays(match_id,revision_sha,recipe,base_sha,track_key,
                timeline_sha,supported_ticks,interruptions,longest,state,elapsed)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(match_id,revision_sha) DO UPDATE SET recipe=excluded.recipe,
                base_sha=excluded.base_sha,track_key=excluded.track_key,timeline_sha=excluded.timeline_sha,
                supported_ticks=excluded.supported_ticks,interruptions=excluded.interruptions,
                longest=excluded.longest,state=excluded.state,elapsed=excluded.elapsed,created_utc=CURRENT_TIMESTAMP""",
                (match,revision,RULE,base_sha,key,file_sha,stats["supported"],stats["interruptions"],
                 stats["longest"],state,elapsed))
        if state=="ready" and (not previous or previous[1]!=file_sha):
            advance(c)
    return dict(mid=match,state=state,elapsed=elapsed,added=stats["supported"]-before["supported"],
                interruptions=stats["interruptions"],longest=stats["longest"])
