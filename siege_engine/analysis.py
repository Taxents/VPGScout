"""CPU-only processing boundary. Child processes never open the live database."""
from __future__ import annotations

import time

_gate=None
_limits=None


def initialize(gate):
    from threadpoolctl import threadpool_limits
    import cv2
    global _gate,_limits
    _gate=gate
    cv2.setNumThreads(1)
    _limits=threadpool_limits(limits=1)


def ready():
    # Warm up both numerical backends on the child process's main thread.
    import os
    from .tracking import solver
    from .scouting import events
    return os.getpid()


def check():
    if _gate is not None and _gate.is_set():
        raise InterruptedError("Analysis suspended")


def reconstruct(root,ctx,obs,kind,source,source_revision,report_key,elapsed=0.,previous=None):
    from .tracking.revision import reconstruct as solve,load_previous
    from .vision.board import finishes,match_clocks
    from .scouting.recognition import bind,gate
    from .scouting.run import compile_run
    start=time.monotonic()
    paired="segments" in obs.meta
    if paired:
        from .media.halves import solve_pair
        if kind!="local_file" or source!="pair:"+source_revision:
            raise ValueError("Invalid paired recording")
        track,timings,orientation,cues,names,binding=solve_pair(obs,ctx,source_revision,check)
        solved=time.monotonic()-binding
    else:
        track,timings=solve(obs,source_revision,pulse=check,previous=load_previous(root,previous))
        solved=time.monotonic()
    board=obs.meta.get("board",{})
    track.meta.update(board=board)
    for meta_key in ("corner_hud_reads", "scoreboard_swatches_bgr", "radar_team_bgr", "radar_occluded_ratio", "radar_pitch_bg_bgr", "lobby_side", "lobby_role_locks", "lobby_sides_map", "hud_screen_facts", "power_bar_releases"):
        if meta_key in obs.meta:
            track.meta[meta_key] = obs.meta[meta_key]
    # 3D Parabolic Ball Smoother: bridge short unobserved lofted-flight gaps (<= 3.0s)
    # strictly inside live play and record bridged telemetry in track.meta.
    try:
        from .tracking.ball_3d import smooth_ball_trajectory_3d
        sm3d = smooth_ball_trajectory_3d(track.xy[:, 22, :], track.live, fps=6.0, max_gap_ticks=18)
        if sm3d.ticks_bridged > 0:
            track.xy[:, 22, :] = sm3d.xy
            track.meta["ball_3d_gaps_bridged"] = sm3d.gaps_bridged
            track.meta["ball_3d_ticks_bridged"] = sm3d.ticks_bridged
    except Exception:
        pass
    check()
    if not paired:
        orientation,cues,names=bind(track,obs,ctx)
    from .scouting.intervals import assess_publication
    legacy_issues=gate(track,ctx,orientation,obs.meta)
    assessment=assess_publication(track,ctx,orientation,obs.meta)
    # Use tiered interval-scoped publication (FULL / PARTIAL / REVIEW) so clean partial
    # broadcasts publish their valid intervals instead of dumping the entire match.
    issues=list(assessment.issues) if not assessment.publishable else []
    quality=track.summary()
    details=dict(origin="presentation",layout=obs.meta.get("layout"),
                 ball=obs.meta.get("model"),missing=obs.meta.get("missing_pts"),
                 hud_alignment=obs.meta.get("hud_alignment"),
                 recognition=names,issues=issues,legacy_issues=legacy_issues,
                 publication_tier=assessment.tier,clean_ratio=assessment.clean_ratio,
                 clean_live_sec=assessment.clean_live_sec,timings=timings,
                 active_players=int(track.direct[:,:22].sum()),active_ball=int(track.direct[:,22].sum()),
                 extraction_sec=obs.meta.get("seconds"),clock_verified=board.get("qualified",False))
    if paired:
        details["local_parts"]=track.meta["local_parts"]
    vocabulary=obs.meta.get("vocabulary_sha")
    if vocabulary is not None:
        details["vocabulary_sha"]=vocabulary
    clocks=match_clocks(obs.meta,len(obs.live))
    goals=finishes(track.analysis_view(),orientation)
    check()
    recognized=time.monotonic()
    run=compile_run(root,ctx,track,source=source,source_type=kind,source_revision=source_revision,
                    report_key=report_key,orientation=orientation,cues=cues,finishes=goals,
                    observations=obs,clocks=clocks,status="REVIEW" if issues else "PUBLISHED",
                    elapsed=elapsed+time.monotonic()-start,diagnostics=details)
    check()
    done=time.monotonic()
    stages=dict(tracking_s=round(solved-start,4),recognition_s=round(recognized-solved,4),
                events_and_encoding_s=round(done-recognized,4))
    return run,dict(quality=quality,issues=issues,recognition=names,solve_sec=round(done-start,3),
                    solver_stages=stages,vocabulary_sha=vocabulary)
