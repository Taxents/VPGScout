"""Non-live FC 27 screen detector & parser (Lobby, HT/FT Match Facts, Player Ratings, Goal Banners).

Runs on cheap I-frame / non-live thumbnails to capture EA game-engine ground truth:
  1. Pre-match Clubs lobby (11 positions, handles, Pro names, archetypes, formation)
  2. Half-time / Full-time Match Facts (EA shots, xG, possession, passes, pass %, tackles, saves)
  3. Player Performance / Ratings rows (binds Pro avatar names <-> positions <-> match stats)
  4. Broadcast goal / live-stat banners
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import numpy as np


@dataclass(frozen=True)
class ScreenFact:
    screen_type: str  # 'lobby' | 'ht_facts' | 'ft_facts' | 'ht_ratings' | 'ft_ratings' | 'goal_banner' | 'live_banner'
    source_pts: float
    side: int | None = None
    team_stats: dict = field(default_factory=dict)
    player_rows: list[dict] = field(default_factory=list)
    builds: list[dict] = field(default_factory=list)


_STAT_PATTERNS = {
    "possession_pct": re.compile(r"(\d{1,2})\s*%?\s*POSSESSION\s*(\d{1,2})", re.I),
    "shots": re.compile(r"(\d{1,2})\s+SHOTS\s+(\d{1,2})", re.I),
    "shots_on_target": re.compile(r"(\d{1,2})\s+SHOTS\s+ON\s+TARGET\s+(\d{1,2})", re.I),
    "xg": re.compile(r"(\d+\.\d{1,2})\s+EXPECTED\s+GOALS\s+(\d+\.\d{1,2})", re.I),
    "passes": re.compile(r"(\d{1,3})\s+PASSES\s+(\d{1,3})", re.I),
    "pass_acc_pct": re.compile(r"(\d{1,3})\s*%?\s*PASS\s+ACCURACY\s*(\d{1,3})", re.I),
    "tackles": re.compile(r"(\d{1,3})\s+TACKLES\s+(\d{1,3})", re.I),
    "tackles_won": re.compile(r"(\d{1,3})\s+TACKLES\s+WON\s+(\d{1,3})", re.I),
    "interceptions": re.compile(r"(\d{1,3})\s+INTERCEPTIONS\s+(\d{1,3})", re.I),
    "saves": re.compile(r"(\d{1,2})\s+SAVES\s+(\d{1,2})", re.I),
}

_ARCHETYPES = frozenset({
    "BOSS", "PROGRESSOR", "MAESTRO", "TARGET", "FINISHER", "MAGICIAN",
    "SHOT STOPPER", "SWEEPER", "PLAYMAKER", "ENGINE", "MARAUDER", "RECYCLER",
})

_LIVE_PASS_BANNER = re.compile(
    r"([A-Z0-9 _\-]{2,24})\s+(\d{2,3})\s+PASSES\s+AT\s+(\d{2,3})\s*%", re.I
)


def classify_nonlive_frame(rgb: np.ndarray, turf_fraction: float) -> str | None:
    """Fast visual heuristic to flag candidate non-live FC 27 stat/lobby screens before OCR."""
    if turf_fraction >= 0.28:
        return None
    h, w, _ = rgb.shape
    # FC 27 menus/Match Facts have dark slate/charcoal backgrounds with high-contrast white headers.
    lum = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2])
    dark_ratio = float((lum < 65.0).mean())
    bright_text = float((lum > 205.0).mean())
    if dark_ratio < 0.35 or not (0.005 <= bright_text <= 0.25):
        return None
    # Distinguish central dark stats card (Match Facts) vs wide pitch/formation grid (Lobby)
    center = rgb[int(h * 0.20):int(h * 0.80), int(w * 0.25):int(w * 0.75)]
    center_green = float(((center[:, :, 1] > center[:, :, 0] + 18) & (center[:, :, 1] > center[:, :, 2] + 15)).mean())
    if center_green >= 0.14:
        return "lobby"
    return "match_facts_or_ratings"


def parse_match_facts_text(lines: list[str], source_pts: float, *, is_fulltime: bool = True) -> ScreenFact | None:
    """Parse OCR lines from an EA FC 27 Half-Time or Full-Time Match Facts screen."""
    joined = "\n".join(line.strip() for line in lines if line and line.strip())
    stats: dict[str, list[float]] = {}
    for key, pat in _STAT_PATTERNS.items():
        m = pat.search(joined)
        if m:
            v0, v1 = float(m.group(1)), float(m.group(2))
            if key != "xg":
                v0, v1 = int(v0), int(v1)
            stats[key] = [v0, v1]
    if len(stats) < 2:
        return None
    return ScreenFact(
        screen_type="ft_facts" if is_fulltime else "ht_facts",
        source_pts=float(source_pts),
        team_stats=stats,
    )


def parse_live_stat_banner(lines: list[str], source_pts: float) -> ScreenFact | None:
    """Parse in-match broadcast stat banners (e.g. 'TRANSFORMERS CF 137 PASSES AT 80%')."""
    joined = " ".join(line.strip() for line in lines if line and line.strip())
    m = _LIVE_PASS_BANNER.search(joined)
    if not m:
        return None
    return ScreenFact(
        screen_type="live_banner",
        source_pts=float(source_pts),
        team_stats={
            "club_label": m.group(1).strip(),
            "passes": int(m.group(2)),
            "pass_acc_pct": int(m.group(3)),
        },
    )


def parse_lobby_builds(cards: list[dict], source_pts: float, *, side: int | None = None) -> ScreenFact | None:
    """Normalize observed pre-match lobby / HT squad cards into structured build facts.

    Strictly records only explicitly observed fields; never infers unobserved PlayStyles.
    """
    builds = []
    rows = []
    for c in cards:
        pos = str(c.get("position", "")).strip().upper()
        handle = str(c.get("handle", "")).strip()
        avatar = str(c.get("avatar_name", "")).strip()
        archetype = str(c.get("archetype", "")).strip().upper()
        if not (pos and (handle or avatar)):
            continue
        rows.append({
            "position": pos,
            "handle": handle,
            "avatar_name": avatar,
            "ovr": int(c["ovr"]) if c.get("ovr") else None,
        })
        if archetype in _ARCHETYPES or c.get("height_cm"):
            builds.append({
                "position": pos,
                "handle": handle,
                "avatar_name": avatar,
                "archetype": archetype if archetype in _ARCHETYPES else "",
                "height_cm": int(c["height_cm"]) if c.get("height_cm") else None,
                "weight_kg": int(c["weight_kg"]) if c.get("weight_kg") else None,
                "observed_playstyles": list(c.get("playstyles", ())),
                "observed_from": "lobby_or_ht_screen",
            })
    if not rows:
        return None
    return ScreenFact(
        screen_type="lobby",
        source_pts=float(source_pts),
        side=side,
        player_rows=rows,
        builds=builds,
    )


def persist_hud_facts(conn, match_id: int, facts: list[ScreenFact]) -> int:
    """Persist parsed ScreenFacts into `match_hud_facts` (idempotent upsert)."""
    from siege_engine.store import canonical
    if not facts:
        return 0
    rows = [
        (
            int(match_id),
            f.screen_type,
            round(float(f.source_pts), 3),
            f.side,
            canonical(f.team_stats),
            canonical(f.player_rows),
            canonical(f.builds),
        )
        for f in facts
    ]
    conn.executemany(
        """INSERT INTO match_hud_facts(match_id,screen_type,source_pts,side,team_stats_json,player_rows_json,builds_json)
           VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(match_id,screen_type,source_pts) DO UPDATE SET
             side=excluded.side, team_stats_json=excluded.team_stats_json,
             player_rows_json=excluded.player_rows_json, builds_json=excluded.builds_json""",
        rows,
    )
    return len(rows)
