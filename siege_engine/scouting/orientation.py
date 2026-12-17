"""5-Way Team Orientation Consensus Engine for FC 27 Clubs VODs.

Eliminates 'Participant sides unresolved' (orientation=None) by fusing 5 orthogonal,
conflict-checked orientation signals instead of relying solely on 4+ overhead OCR votes:
  1. Overhead / handle / avatar-alias OCR votes (supports unanimous 1-team reads >= 2)
  2. Goal-direction mathematical proof (ball crossing defended goal on scoreboard deltas)
  3. Scoreboard kit-color swatch matching against radar dot LAB clusters
  4. Streamer identity / controlled-player cursor prior
  5. Pre-match lobby side evidence
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class OrientationDecision:
    winner: int | None
    basis: str
    swatch_vote: int | None = None
    streamer_vote: int | None = None
    lobby_vote: int | None = None
    confidence: float = 0.0


def swatch_orientation(
    scoreboard_swatches_bgr: tuple[np.ndarray, np.ndarray] | None,
    radar_team_bgr: tuple[np.ndarray, np.ndarray] | None,
    *,
    min_margin: float = 15.0,
) -> tuple[int | None, float]:
    """Match Home/Away scoreboard kit swatches against Radar Team 0/1 colors in LAB space.

    Returns `(orientation, margin)` where orientation=0 means Radar Team 0 == Home,
    orientation=1 means Radar Team 0 == Away, or `(None, 0.0)` if ambiguous.
    """
    if scoreboard_swatches_bgr is None or radar_team_bgr is None:
        return None, 0.0
    try:
        import cv2

        def _to_lab(bgr) -> np.ndarray:
            arr = np.asarray(bgr, dtype=np.uint8).reshape(1, 1, 3)
            return cv2.cvtColor(arr, cv2.COLOR_BGR2LAB).reshape(3).astype(np.float32)

        h_lab, a_lab = _to_lab(scoreboard_swatches_bgr[0]), _to_lab(scoreboard_swatches_bgr[1])
        t0_lab, t1_lab = _to_lab(radar_team_bgr[0]), _to_lab(radar_team_bgr[1])
        # Direct: Home=Team0, Away=Team1 (orientation=0)
        d_direct = float(np.linalg.norm(h_lab - t0_lab) + np.linalg.norm(a_lab - t1_lab))
        # Swapped: Home=Team1, Away=Team0 (orientation=1)
        d_swap = float(np.linalg.norm(h_lab - t1_lab) + np.linalg.norm(a_lab - t0_lab))
        margin = abs(d_swap - d_direct)
        if margin < min_margin:
            return None, margin
        return (0 if d_direct < d_swap else 1), margin
    except Exception:
        return None, 0.0


def resolve_orientation_5way(
    *,
    votes: list[int],
    conflicts: int,
    present_teams: int,
    score_sides: list[int],
    swatch_vote: int | None = None,
    streamer_vote: int | None = None,
    lobby_vote: int | None = None,
) -> OrientationDecision:
    """Resolve team orientation (0 or 1) using strict conflict-checked 5-way consensus."""
    v0, v1 = int(votes[0]), int(votes[1])
    s0, s1 = int(score_sides[0]), int(score_sides[1])

    # Determine leading OCR side (if any)
    ocr_side: int | None = None
    if v0 > v1 and v0 >= 4 * v1:
        ocr_side = 0
    elif v1 > v0 and v1 >= 4 * v0:
        ocr_side = 1

    # 1. Strong classic OCR consensus (both teams >=3 or single team >=4, no score contradiction)
    if ocr_side is not None:
        w = ocr_side
        opp = 1 - w
        if not (score_sides[opp] >= 2 and score_sides[opp] > score_sides[w]):
            if (present_teams >= 2 and votes[w] >= 3) or votes[w] >= 4:
                return OrientationDecision(w, "ocr_strong", swatch_vote, streamer_vote, lobby_vote, 0.99)

    # 2. Unanimous OCR corroborated by goal direction (1+ OCR + 1+ goal, zero conflicts)
    if conflicts == 0 and ocr_side is not None:
        w = ocr_side
        opp = 1 - w
        if votes[w] >= 1 and votes[opp] == 0 and score_sides[w] >= 1 and score_sides[opp] == 0:
            return OrientationDecision(w, "ocr_plus_goal", swatch_vote, streamer_vote, lobby_vote, 0.99)

    # 3. Pure Goal-Direction Proof (>=2 unambiguous goals into opponent's net, zero opposing goals/OCR)
    for w in (0, 1):
        opp = 1 - w
        if score_sides[w] >= 2 and score_sides[opp] == 0 and votes[opp] == 0 and conflicts == 0:
            aux = [x for x in (swatch_vote, streamer_vote, lobby_vote) if x is not None]
            if not aux or aux.count(opp) == 0:
                return OrientationDecision(w, "goal_direction_proof", swatch_vote, streamer_vote, lobby_vote, 0.98)

    # 4. Multi-source auxiliary consensus (Scoreboard Swatches + Streamer Side + Lobby + OCR/Goal)
    evidence: list[tuple[str, int, float]] = []
    if ocr_side is not None and conflicts == 0 and votes[1 - ocr_side] == 0:
        evidence.append(("ocr", ocr_side, 1.0))
    if s0 >= 1 and s1 == 0:
        evidence.append(("goal", 0, 1.2))
    elif s1 >= 1 and s0 == 0:
        evidence.append(("goal", 1, 1.2))
    if swatch_vote in (0, 1):
        evidence.append(("swatch", swatch_vote, 1.1))
    if streamer_vote in (0, 1):
        evidence.append(("streamer", streamer_vote, 0.9))
    if lobby_vote in (0, 1):
        evidence.append(("lobby", lobby_vote, 1.0))

    if evidence:
        side_scores = [0.0, 0.0]
        side_sources = [[], []]
        for name, side, weight in evidence:
            side_scores[side] += weight
            side_sources[side].append(name)
        w = 0 if side_scores[0] >= side_scores[1] else 1
        opp = 1 - w
        # Require at least 2 agreeing orthogonal sources and ZERO opposing sources
        if len(side_sources[w]) >= 2 and len(side_sources[opp]) == 0 and conflicts == 0:
            conf = min(0.98, 0.85 + 0.04 * len(side_sources[w]))
            return OrientationDecision(
                w,
                "consensus:" + "+".join(side_sources[w]),
                swatch_vote,
                streamer_vote,
                lobby_vote,
                conf,
            )

    return OrientationDecision(None, "unresolved", swatch_vote, streamer_vote, lobby_vote, 0.0)
