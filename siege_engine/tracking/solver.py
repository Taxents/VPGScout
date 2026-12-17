"""Offline local reconstruction. Unpublished candidates never mutate the baseline."""
from __future__ import annotations

import time
import numpy as np

from . import geometry, players, ball, smoother, anonymous, kits, shot_edges, pitch, occlusions
from .timeline import Timeline, LIVE, CUT, REFERENCE, CAMERA_OK


def _clock(o):
    """Retain original timing. Unobserved centres get grid time and no detections."""
    pts = o.pts[2::5].copy()
    bad = pts == np.iinfo(np.int64).min
    num,den = o.meta["timebase"]
    pts[bad] = o.meta["origin_pts"] + np.rint(
        (5*np.flatnonzero(bad)+2)*den/(30*num)).astype(np.int64)
    if np.any(np.diff(pts)<=0):
        raise ValueError("Non-monotone source clock")
    return pts, bad


def solve(obs, *, pulse=lambda: None):
    if hasattr(obs, "keeper_marks"):
        obs._check_keeper_marks()
    # Camera-only filtering must never alter sealed optical measurements,
    # the ball solve or provenance checks on the original sensor banks.
    raw = obs
    obs = occlusions.screened(raw)
    meta = obs.meta
    pts, bad = _clock(obs)
    track = Timeline.empty(meta["match_id"],pts,meta["timebase"],grid_hz=6,
                           clock=meta["clock"],origin_pts=meta["origin_pts"],
                           start_us=meta.get("start_us",0),vod=meta.get("vod",""),
                           absent_pts=np.flatnonzero(bad).tolist())
    track.flags[obs.live & ~bad] |= LIVE
    track.flags[obs.cut] |= CUT
    if "layout" in meta:
        track.meta["hud_layout"] = meta["layout"]
    timings = {}
    appearance = (kits.Appearance(obs) if obs.motion is not None or
                  obs.markers is not None else None)

    def finish_paths():
        anonymous.complete(track, withheld=appearance.withheld if appearance is not None else None)
        # Terminal measurements reuse the original shirt calibration. They
        # never re-enter player association, interpolation or the ball solve.
        shot_edges.recover(track, obs, appearance)
        if getattr(obs, "glyphs", None) is not None:
            from .marker_players import recover
            recover(track, obs, appearance)
        # Convert the primary track and camera rays together before a
        # supplementary observation can influence the pitch calibration.
        pitch.apply(track, obs)

    def finish_display():
        anonymous.display_references(track)
        if getattr(obs, "keeper_marks", None) is not None:
            from .goal_markers import recover
            recover(track, obs, appearance)
        if track.meta.get("corner_setups"):
            from .corner_players import audit
            audit(track, obs, appearance)

    for name,step in (("register",lambda:geometry.register(track,obs)),
                      ("players",lambda:players.associate(track,obs,appearance=appearance)),
                      ("ball",lambda:ball.recover(track,raw,fresh=True)),
                      ("smooth",finish_paths),
                      ("reference",finish_display)):
        pulse()
        begin = time.monotonic()
        step()
        timings[name] = round(time.monotonic()-begin,4)
    track.meta["pose_ticks"] = int(((track.flags & CAMERA_OK)>0).sum())
    return track.validate(),timings


def enrich(track, obs, *, pulse=lambda: None):
    """Read-only legacy migration. Accept only extra evidence on unsupported rows."""
    if (track.meta["match_id"] != obs.meta["match_id"] or len(track.pts) != len(obs.live)
            or not np.array_equal(track.live,obs.live)):
        raise ValueError("Mismatched sensor revision or live mask")
    import copy
    out = copy.deepcopy(track)
    pulse()
    players.recover(out,obs)
    pulse()
    ball.recover(out,obs)
    pulse()
    smoother.bridge(out)
    fixed = track.supported
    if not (np.array_equal(out.xy[fixed],track.xy[fixed]) and
            np.array_equal(out.source[fixed],track.source[fixed]) and
            np.array_equal(out.live,track.live)):
        raise ValueError("Existing evidence was modified")
    b,a = track.summary(),out.summary()
    for key in ("player_jumps","ball_jumps","missing","longest"):
        if a[key] > b[key]:
            raise ValueError("Tracking regression in " + key)
    return out.validate()


def preserve_prefix(candidate, previous, first_changed):
    """An incremental recomputation may replace only the requested half-open suffix."""
    if not 0 <= first_changed <= len(candidate.pts) or candidate.meta["match_id"] != previous.meta["match_id"]:
        raise ValueError("Unbound replay revision")
    if (candidate.meta["timebase"] != previous.meta["timebase"] or
            not np.array_equal(candidate.pts[:first_changed],previous.pts[:first_changed])):
        raise ValueError("Prefix presentation times changed")
    from . import corner_audit, corner_sites
    corners = corner_sites.holds(candidate)
    conflicts = corner_audit.rows(candidate)
    candidate.copy_camera(previous, 0, first_changed)
    for field in ("flags","source","xy","sigma","z","disputes"):
        getattr(candidate,field)[:first_changed] = getattr(previous,field)[:first_changed]
    old = [[r[0],r[1],min(r[2],first_changed),*r[3:]] for r in previous.repairs if r[1]<first_changed]
    new = [[r[0],max(r[1],first_changed),r[2],*r[3:]] for r in candidate.repairs if r[2]>first_changed]
    candidate.repairs = old+new
    candidate.meta["pose_ticks"] = int(np.count_nonzero(candidate.flags & CAMERA_OK))
    pitch.splice_metric(candidate,previous,first_changed,len(candidate.pts))
    corner_sites.splice(candidate, previous, corners, first_changed, len(candidate.pts))
    corner_audit.splice(candidate, previous, conflicts, first_changed, len(candidate.pts))
    return candidate.validate()
