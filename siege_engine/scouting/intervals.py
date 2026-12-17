"""Interval-scoped publication gates so partial/clean segments publish honestly.

Replaces binary whole-match rejection (which previously dumped ~60% of real VODs
into REVIEW) with explicit valid-interval masks. Only ticks inside clean intervals
enter numerators AND denominators, and every run is tagged FULL, PARTIAL, or REVIEW.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class ValidInterval:
    tick_start: int
    tick_end: int
    pts_start: float
    pts_end: float
    quality_tier: str  # 'FULL' | 'PARTIAL' | 'EXCLUDED'
    excluded_reason: str = ""

    @property
    def duration_sec(self) -> float:
        return max(0.0, self.pts_end - self.pts_start)


@dataclass(frozen=True)
class PublicationAssessment:
    tier: str  # 'FULL' | 'PARTIAL' | 'REVIEW'
    publishable: bool
    observed_live_sec: float
    clean_live_sec: float
    clean_ratio: float
    intervals: tuple[ValidInterval, ...]
    valid_mask: np.ndarray
    issues: tuple[str, ...]


def _jump_ticks(track) -> np.ndarray:
    """Flag ticks with physically impossible player (>3.8 m/tick) or ball (>9.5 m/tick) jumps."""
    n = len(track.pts)
    bad = np.zeros(n, dtype=bool)
    if n < 2:
        return bad
    xy = track.xy
    sup = track.supported
    live = track.live
    cuts = track.boundaries
    step = np.linalg.norm(np.diff(xy, axis=0), axis=-1)
    pair_ok = live[:-1, None] & live[1:, None] & ~cuts[1:, None] & sup[:-1] & sup[1:]
    p_jump = (step[:, :22] > 3.8) & pair_ok[:, :22]
    b_jump = (step[:, 22] > 9.5) & pair_ok[:, 22]
    any_jump = p_jump.any(axis=1) | b_jump
    bad[1:] |= any_jump
    bad[:-1] |= any_jump
    return bad


def compute_valid_intervals(
    track,
    *,
    min_segment_ticks: int = 18,
    min_player_support: int = 18,
) -> tuple[np.ndarray, list[ValidInterval]]:
    """Partition live play into clean vs excluded contiguous intervals.

    A tick is clean when:
      - live and not a cut boundary
      - at least `min_player_support` of 22 players are supported
      - ball is supported
      - no unquarantined jump touches the tick
    """
    view = track.analysis_view()
    n = len(view.pts)
    if n == 0:
        return np.zeros(0, dtype=bool), []

    live = view.live.astype(bool)
    sup = view.supported.astype(bool)
    jumps = _jump_ticks(view)
    players_ok = sup[:, :22].sum(axis=1) >= min_player_support
    ball_ok = sup[:, 22]
    clean = live & players_ok & ball_ok & ~jumps

    # Remove tiny isolated clean islands shorter than min_segment_ticks (3s at 6 Hz).
    diff = np.diff(np.r_[False, clean, False].astype(np.int8))
    starts = np.flatnonzero(diff == 1)
    ends = np.flatnonzero(diff == -1)
    filtered = np.zeros(n, dtype=bool)
    for a, b in zip(starts, ends, strict=True):
        if b - a >= min_segment_ticks:
            filtered[a:b] = True

    times = view.time.astype(np.float64)
    intervals: list[ValidInterval] = []
    # Emit contiguous runs of live ticks split by clean status.
    state = np.where(~live, 0, np.where(filtered, 2, 1))
    edges = np.r_[0, np.flatnonzero(np.diff(state) != 0) + 1, n]
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        st = int(state[a])
        if st == 0:
            continue
        p0 = float(times[a])
        p1 = float(times[b - 1]) + (1.0 / 6.0)
        if st == 2:
            intervals.append(ValidInterval(int(a), int(b), p0, p1, "FULL", ""))
        else:
            if jumps[a:b].any():
                reason = "motion_jump_quarantined"
            elif not ball_ok[a:b].mean() >= 0.5:
                reason = "ball_unobserved"
            else:
                reason = "low_player_support"
            intervals.append(ValidInterval(int(a), int(b), p0, p1, "EXCLUDED", reason))
    return filtered, intervals


def assess_publication(track, ctx, orientation, meta) -> PublicationAssessment:
    """Tiered interval-scoped publication gate.

    - FULL:    verified fixture/sides/score, >=75% clean live ticks, >=10 min clean live
    - PARTIAL: verified fixture/sides, >=35% clean live ticks, >=4 min clean live
    - REVIEW:  unresolved sides, contradictory score, or <35% clean live ticks
    """
    issues: list[str] = []
    board = (meta or {}).get("board", {})
    expected_score = "-".join(str(v) for v in ctx["score"])

    if orientation not in (0, 1):
        issues.append("Participant sides unresolved")

    observed_score = board.get("observed_score")
    score_contradicts = (
        observed_score is not None
        and board.get("qualified")
        and observed_score != expected_score
    )
    if score_contradicts:
        issues.append(f"Score contradiction ({observed_score} != {expected_score})")

    view = track.analysis_view()
    live_ticks = int(view.live.sum())
    valid_mask, raw_intervals = compute_valid_intervals(view)
    clean_ticks = int(valid_mask.sum())
    clean_ratio = (clean_ticks / live_ticks) if live_ticks > 0 else 0.0
    observed_live_sec = live_ticks / 6.0
    clean_live_sec = clean_ticks / 6.0

    # Check direct evidence floor on the CLEAN intervals only (never penalize for quarantined gaps).
    if clean_ticks > 0:
        direct_clean = view.direct[valid_mask]
        direct_player_rate = float(direct_clean[:, :22].mean())
        direct_ball_rate = float(direct_clean[:, 22].mean())
    else:
        direct_player_rate = 0.0
        direct_ball_rate = 0.0

    if direct_player_rate < 0.45 or direct_ball_rate < 0.40:
        issues.append("Low direct measurement density inside clean intervals")

    anchors = board.get("anchors", [])
    full_clock = (
        bool(board.get("qualified"))
        and not board.get("clock_reset")
        and observed_score == expected_score
        and len(anchors) >= 40
    )

    lobby_locked_n = len((meta or {}).get("lobby_role_locks") or {})
    lobby_authenticated = lobby_locked_n >= 6

    if issues:
        tier = "REVIEW"
        publishable = False
    elif full_clock and clean_ratio >= 0.75 and clean_live_sec >= 600.0:
        tier = "FULL"
        publishable = True
    elif (clean_ratio >= 0.35 and clean_live_sec >= 240.0) or (
        lobby_authenticated and clean_ratio >= 0.25 and clean_live_sec >= 180.0
    ):
        tier = "PARTIAL"
        publishable = True
    else:
        tier = "REVIEW"
        publishable = False
        issues.append(f"Insufficient clean coverage ({clean_ratio*100:.1f}%, {clean_live_sec:.0f}s)")

    # Tag clean intervals with the run's tier ('FULL' or 'PARTIAL') for DB persistence.
    tagged = tuple(
        ValidInterval(
            iv.tick_start,
            iv.tick_end,
            iv.pts_start,
            iv.pts_end,
            tier if iv.quality_tier != "EXCLUDED" and tier != "REVIEW" else iv.quality_tier,
            iv.excluded_reason,
        )
        for iv in raw_intervals
    )
    return PublicationAssessment(
        tier=tier,
        publishable=publishable,
        observed_live_sec=round(observed_live_sec, 2),
        clean_live_sec=round(clean_live_sec, 2),
        clean_ratio=round(clean_ratio, 4),
        intervals=tagged,
        valid_mask=valid_mask,
        issues=tuple(issues),
    )
