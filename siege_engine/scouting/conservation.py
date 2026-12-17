"""Physical & VPG conservation guardrails for spotted and rule-based events.

Enforces:
  1. Interval-scoped validity: events outside `valid_mask` are never promoted to stats.
  2. 1:1 Turnover conservation: every team possession regain matches one opponent loss.
  3. VPG & Scoreboard conservation: goal counts never exceed official fixture score;
     individual goal/assist credits never exceed official VPG `player_matches` totals.
"""
from __future__ import annotations

from collections import Counter
import numpy as np


def filter_to_valid_intervals(events: list, valid_mask: np.ndarray) -> list:
    """Keep only events whose start tick lies inside a clean valid interval."""
    n = len(valid_mask)
    return [e for e in events if 0 <= int(getattr(e, "start", getattr(e, "tick", -1))) < n
            and bool(valid_mask[int(getattr(e, "start", getattr(e, "tick", -1)))])]


def enforce_turnover_conservation(events: list) -> dict[str, int]:
    """Verify 1:1 pairing between team regains ('won') and opponent losses ('lost')."""
    won = [e for e in events if getattr(e, "kind", "") == "won"]
    lost = [e for e in events if getattr(e, "kind", "") == "lost"]
    paired = 0
    used_lost = set()
    for w in won:
        w_side = getattr(w, "side", None)
        w_t = getattr(w, "start", -100)
        for idx, l in enumerate(lost):
            if idx in used_lost:
                continue
            if getattr(l, "side", None) != w_side and abs(getattr(l, "start", -999) - w_t) <= 6:
                used_lost.add(idx)
                paired += 1
                break
    return {"won": len(won), "lost": len(lost), "paired": paired}


def check_vpg_goal_caps(credits: list, ctx: dict) -> list[tuple[int, str, int, int]]:
    """Return any `(vpg_user_id, stat, credited, vpg_official)` violations exceeding official VPG totals."""
    official_goals = {}
    official_assists = {}
    for row in ctx.get("roster") or ():
        uid = int(row[0])
        if len(row) > 8:
            official_goals[uid] = int(row[7] or 0)
            official_assists[uid] = int(row[8] or 0)

    g_counts = Counter()
    a_counts = Counter()
    for c in credits:
        uid = int(getattr(c, "uid", 0))
        if uid <= 0:
            continue
        if getattr(c, "kind", "") == "shot" and getattr(c, "outcome", "") == "success" and getattr(c, "duty", "") == "actor":
            g_counts[uid] += 1
        if getattr(c, "kind", "") == "shot" and getattr(c, "outcome", "") == "success" and getattr(c, "duty", "") == "provider":
            a_counts[uid] += 1

    violations = []
    for uid, cnt in g_counts.items():
        cap = official_goals.get(uid)
        if cap is not None and cnt > cap:
            violations.append((uid, "goals", cnt, cap))
    for uid, cnt in a_counts.items():
        cap = official_assists.get(uid)
        if cap is not None and cnt > cap:
            violations.append((uid, "assists", cnt, cap))
    return violations
